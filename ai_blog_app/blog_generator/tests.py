"""Tests for auth flows, pages, the generation job API, services, and models."""

import os
import tempfile
from pathlib import Path
from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse

from .jobs import run_generation_job
from .models import Blog, GenerationJob
from .rendering import render_article_html
from .services import GenerationError, generate_blog_from_transcription, generate_blog_from_youtube

YT_LINK = "https://www.youtube.com/watch?v=abc12345678"


def create_user(username="tester", password="StrongPass!123"):
    return User.objects.create_user(username=username, email=f"{username}@example.com", password=password)


class SignupTests(TestCase):
    def test_signup_creates_user_and_logs_in(self):
        response = self.client.post(
            reverse("signup"),
            {
                "username": "newuser",
                "email": "newuser@example.com",
                "password": "StrongPass!123",
                "repeatPassword": "StrongPass!123",
            },
        )
        self.assertEqual(response.status_code, 302)
        self.assertTrue(User.objects.filter(username="newuser").exists())
        self.assertIn("_auth_user_id", self.client.session)

    def test_signup_rejects_password_mismatch(self):
        response = self.client.post(
            reverse("signup"),
            {
                "username": "newuser",
                "email": "newuser@example.com",
                "password": "StrongPass!123",
                "repeatPassword": "Different!123",
            },
        )
        self.assertContains(response, "do not match")
        self.assertEqual(User.objects.count(), 0)

    def test_signup_rejects_duplicate_username(self):
        create_user("taken")
        response = self.client.post(
            reverse("signup"),
            {
                "username": "taken",
                "email": "new@example.com",
                "password": "StrongPass!123",
                "repeatPassword": "StrongPass!123",
            },
        )
        self.assertContains(response, "already taken")
        self.assertEqual(User.objects.count(), 1)

    def test_signup_rejects_weak_password(self):
        response = self.client.post(
            reverse("signup"),
            {
                "username": "newuser",
                "email": "newuser@example.com",
                "password": "123",
                "repeatPassword": "123",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(User.objects.count(), 0)


class LoginLogoutTests(TestCase):
    def setUp(self):
        self.user = create_user()

    def test_login_with_valid_credentials(self):
        response = self.client.post(reverse("login"), {"username": "tester", "password": "StrongPass!123"})
        self.assertEqual(response.status_code, 302)

    def test_login_with_invalid_credentials(self):
        response = self.client.post(reverse("login"), {"username": "tester", "password": "wrong"})
        self.assertContains(response, "Invalid username or password")

    def test_logout_only_accepts_post(self):
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(reverse("logout")).status_code, 405)
        self.assertEqual(self.client.post(reverse("logout")).status_code, 302)
        self.assertNotIn("_auth_user_id", self.client.session)


class PageTests(TestCase):
    def setUp(self):
        self.user = create_user()

    def test_index_requires_login(self):
        response = self.client.get(reverse("index"))
        self.assertEqual(response.status_code, 302)
        self.assertIn("/login/", response["Location"])

    def test_index_renders_when_logged_in(self):
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(reverse("index")).status_code, 200)

    def test_my_blogs_lists_only_own_articles(self):
        other = create_user("other")
        Blog.objects.create(user=self.user, youtube_link=YT_LINK, content="mine")
        Blog.objects.create(
            user=other, youtube_title="Other blog", youtube_link=YT_LINK, content="theirs"
        )
        self.client.force_login(self.user)
        response = self.client.get(reverse("all_blogs"))
        self.assertContains(response, "mine")
        self.assertNotContains(response, "Other blog")

    def test_my_blogs_is_paginated(self):
        for index in range(7):
            Blog.objects.create(user=self.user, youtube_link=YT_LINK, content=f"article {index}")
        self.client.force_login(self.user)

        page_one = self.client.get(reverse("all_blogs"))
        self.assertEqual(len(page_one.context["blogs"]), 6)
        self.assertTrue(page_one.context["page_obj"].has_next())

        page_two = self.client.get(reverse("all_blogs"), {"page": 2})
        self.assertEqual(len(page_two.context["blogs"]), 1)
        self.assertFalse(page_two.context["page_obj"].has_next())

    def test_blog_details_only_visible_to_owner(self):
        other = create_user("other")
        blog = Blog.objects.create(user=self.user, youtube_link=YT_LINK, content="secret-ish")
        self.client.force_login(other)
        self.assertEqual(self.client.get(reverse("blog_details", args=[blog.pk])).status_code, 404)
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(reverse("blog_details", args=[blog.pk])).status_code, 200)

    def test_blog_details_renders_markdown(self):
        blog = Blog.objects.create(
            user=self.user, youtube_link=YT_LINK, content="# Heading\n\nSome **bold** text."
        )
        self.client.force_login(self.user)
        response = self.client.get(reverse("blog_details", args=[blog.pk]))
        self.assertContains(response, "<h1>Heading</h1>")
        self.assertContains(response, "<strong>bold</strong>")


@override_settings(GENERATION_ASYNC=False)
class GenerateBlogSyncApiTests(TestCase):
    """The generation endpoint running synchronously (GENERATION_ASYNC=False)."""

    def setUp(self):
        self.user = create_user()
        self.client.force_login(self.user)
        self.url = reverse("generate_blog")

    def post_payload(self, payload):
        import json

        return self.client.post(self.url, data=json.dumps(payload), content_type="application/json")

    def test_rejects_get_requests(self):
        self.assertEqual(self.client.get(self.url).status_code, 400)

    def test_rejects_invalid_json(self):
        response = self.client.post(self.url, data="not-json", content_type="application/json")
        self.assertEqual(response.status_code, 400)

    def test_rejects_missing_link(self):
        self.assertEqual(self.post_payload({}).status_code, 400)
        self.assertEqual(self.post_payload({"link": "   "}).status_code, 400)

    def test_rejects_invalid_urls(self):
        for bad_link in ("not-a-url", "javascript:alert(1)"):
            with self.subTest(link=bad_link):
                response = self.post_payload({"link": bad_link})
                self.assertEqual(response.status_code, 400)
                self.assertIn("error", response.json())

    def test_requires_authentication(self):
        self.client.logout()
        response = self.post_payload({"link": YT_LINK})
        self.assertEqual(response.status_code, 401)

    @patch("blog_generator.views.run_generation_job", side_effect=lambda job_id: run_generation_job(job_id))
    @patch("blog_generator.jobs.generate_blog_from_youtube")
    def test_success_saves_blog(self, mock_pipeline, _mock_runner):
        mock_pipeline.return_value = ("A Great Video", "Paragraph one.\n\nParagraph two.")
        response = self.post_payload({"link": YT_LINK})

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["title"], "A Great Video")
        self.assertIn("Paragraph one.", data["content"])
        self.assertIn("<p>Paragraph one.</p>", data["content_html"])

        blog = Blog.objects.get()
        self.assertEqual(blog.user, self.user)
        self.assertEqual(blog.youtube_title, "A Great Video")
        self.assertEqual(blog.youtube_link, YT_LINK)
        mock_pipeline.assert_called_once_with(YT_LINK)

    @patch("blog_generator.views.run_generation_job", side_effect=lambda job_id: run_generation_job(job_id))
    @patch("blog_generator.jobs.generate_blog_from_youtube")
    def test_failure_returns_error_and_saves_nothing(self, mock_pipeline, _mock_runner):
        mock_pipeline.side_effect = GenerationError("Transcription failed. Please try again later.")
        response = self.post_payload({"link": YT_LINK})

        self.assertEqual(response.status_code, 500)
        self.assertIn("error", response.json())
        self.assertEqual(Blog.objects.count(), 0)
        job = GenerationJob.objects.get()
        self.assertEqual(job.status, GenerationJob.Status.FAILED)
        self.assertEqual(job.error_message, "Transcription failed. Please try again later.")


class GenerateJobApiTests(TestCase):
    """The default async mode: POST returns 202 immediately, status is polled."""

    def setUp(self):
        self.user = create_user()
        self.client.force_login(self.user)
        self.url = reverse("generate_blog")
        self.status_url = reverse("generate_blog_status", args=[0])  # template; replaced per test

    def status_url_for(self, job_id):
        return reverse("generate_blog_status", args=[job_id])

    @patch("blog_generator.views.start_generation_job")
    @patch("blog_generator.jobs.generate_blog_from_youtube", return_value=("T", "A"))
    def test_async_mode_returns_202_and_completes_inline(self, mock_pipeline, mock_start):
        # Make the "background" call run the worker synchronously so the test is
        # deterministic: no real thread, no sleeps.
        mock_start.side_effect = lambda job_id: run_generation_job(job_id)

        response = self.client.post(self.url, data='{"link": "%s"}' % YT_LINK, content_type="application/json")
        self.assertEqual(response.status_code, 202)
        job_id = response.json()["job_id"]
        mock_pipeline.assert_called_once_with(YT_LINK)

        data = self.client.get(self.status_url_for(job_id)).json()
        self.assertEqual(data["status"], "completed")
        self.assertEqual(data["title"], "T")
        self.assertIn("<p>A</p>", data["content_html"])

        job = GenerationJob.objects.get(pk=job_id)
        self.assertEqual(job.status, GenerationJob.Status.COMPLETED)
        self.assertEqual(job.blog.user, self.user)

    def test_status_polling_states(self):
        job = GenerationJob.objects.create(user=self.user, youtube_link=YT_LINK)
        data = self.client.get(self.status_url_for(job.pk)).json()
        self.assertEqual(data["status"], "pending")

        job.status = GenerationJob.Status.FAILED
        job.error_message = "OPENAI_API_KEY is not configured on the server."
        job.save()
        data = self.client.get(self.status_url_for(job.pk)).json()
        self.assertEqual(data["status"], "failed")
        self.assertEqual(data["error"], "OPENAI_API_KEY is not configured on the server.")

    def test_status_only_visible_to_owner(self):
        other = create_user("other")
        job = GenerationJob.objects.create(user=other, youtube_link=YT_LINK)
        self.assertEqual(self.client.get(self.status_url_for(job.pk)).status_code, 404)

    def test_status_requires_authentication(self):
        self.client.logout()
        self.assertEqual(self.client.get(self.status_url_for(1)).status_code, 302)


class ServiceTests(TestCase):
    def test_missing_openai_key_raises_generation_error(self):
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(GenerationError):
                generate_blog_from_transcription("some transcript")

    @patch("blog_generator.services.generate_blog_from_transcription", return_value="Article")
    @patch("blog_generator.services.fetch_video_title", return_value="Captions Title")
    @patch("blog_generator.services.download_audio")
    @patch("blog_generator.services.fetch_youtube_transcript", return_value="caption text here")
    def test_captions_path_skips_download(self, mock_fetch, mock_download, _mock_title, _mock_llm):
        """When captions exist, no audio is downloaded and the title is fetched."""
        title, article = generate_blog_from_youtube(YT_LINK)
        self.assertEqual((title, article), ("Captions Title", "Article"))
        mock_fetch.assert_called_once_with(YT_LINK)
        mock_download.assert_not_called()

    @patch("blog_generator.services.generate_blog_from_transcription", return_value="Article")
    @patch("blog_generator.services.transcribe_audio", return_value="transcript text")
    @patch("blog_generator.services.download_audio", return_value=(Path("/tmp/fake.mp3"), "Title"))
    @patch("blog_generator.services.fetch_youtube_transcript", return_value=None)
    def test_fallback_uses_download_and_transcription(
        self, _mock_fetch, mock_download, mock_transcribe, _mock_llm
    ):
        title, article = generate_blog_from_youtube(YT_LINK)
        self.assertEqual((title, article), ("Title", "Article"))
        mock_download.assert_called_once_with(YT_LINK)
        mock_transcribe.assert_called_once_with(Path("/tmp/fake.mp3"))

    @patch("blog_generator.services.transcribe_audio", side_effect=GenerationError("Transcription failed."))
    @patch("blog_generator.services.download_audio")
    @patch("blog_generator.services.fetch_youtube_transcript", return_value=None)
    def test_temp_audio_deleted_when_transcription_fails(self, _mock_fetch, mock_download, _mock_transcribe):
        with tempfile.TemporaryDirectory() as tmp_dir:
            audio_path = Path(tmp_dir) / "audio.mp3"
            audio_path.write_bytes(b"fake audio")
            mock_download.return_value = (audio_path, "Title")

            with self.assertRaises(GenerationError):
                generate_blog_from_youtube(YT_LINK)
            self.assertFalse(audio_path.exists())

    def test_extract_video_id(self):
        from .services import extract_video_id

        cases = {
            "https://www.youtube.com/watch?v=dQw4w9WgXcQ": "dQw4w9WgXcQ",
            "https://youtu.be/dQw4w9WgXcQ": "dQw4w9WgXcQ",
            "https://www.youtube.com/shorts/dQw4w9WgXcQ": "dQw4w9WgXcQ",
            "https://www.youtube.com/embed/dQw4w9WgXcQ": "dQw4w9WgXcQ",
            "https://example.com/notyoutube": None,
        }
        for link, expected in cases.items():
            with self.subTest(link=link):
                self.assertEqual(extract_video_id(link), expected)


class RenderingTests(TestCase):
    def test_markdown_is_converted(self):
        html = render_article_html("# Title\n\n**bold** and *italic*")
        self.assertIn("<h1>Title</h1>", html)
        self.assertIn("<strong>bold</strong>", html)
        self.assertIn("<em>italic</em>", html)

    def test_raw_html_is_escaped(self):
        html = render_article_html("<script>alert(1)</script>\n\nSafe paragraph.")
        self.assertNotIn("<script>", html)
        self.assertIn("&lt;script&gt;", html)
        self.assertIn("<p>Safe paragraph.</p>", html)

    def test_empty_text(self):
        self.assertEqual(render_article_html(""), "")


class BlogModelTests(TestCase):
    def test_str_uses_title_when_available(self):
        user = create_user()
        blog = Blog.objects.create(user=user, youtube_title="Hello", youtube_link=YT_LINK, content="x")
        self.assertEqual(str(blog), "Hello")

    def test_str_falls_back_to_id(self):
        user = create_user()
        blog = Blog.objects.create(user=user, youtube_link=YT_LINK, content="x")
        self.assertEqual(str(blog), f"Blog #{blog.pk}")


class GenerationJobModelTests(TestCase):
    def test_defaults_and_str(self):
        user = create_user()
        job = GenerationJob.objects.create(user=user, youtube_link=YT_LINK)
        self.assertEqual(job.status, GenerationJob.Status.PENDING)
        self.assertIn("pending", str(job))
