"""Tests for auth flows, pages, the blog-generation API, and the Blog model."""

import os
from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from .models import Blog
from .services import GenerationError, generate_blog_from_transcription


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
        Blog.objects.create(user=self.user, youtube_link="https://www.youtube.com/watch?v=1", content="mine")
        Blog.objects.create(
            user=other, youtube_title="Other blog", youtube_link="https://www.youtube.com/watch?v=2", content="theirs"
        )
        self.client.force_login(self.user)
        response = self.client.get(reverse("all_blogs"))
        self.assertContains(response, "mine")
        self.assertNotContains(response, "Other blog")

    def test_blog_details_only_visible_to_owner(self):
        other = create_user("other")
        blog = Blog.objects.create(
            user=self.user, youtube_link="https://www.youtube.com/watch?v=1", content="secret-ish"
        )
        self.client.force_login(other)
        self.assertEqual(self.client.get(reverse("blog_details", args=[blog.pk])).status_code, 404)
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(reverse("blog_details", args=[blog.pk])).status_code, 200)


class GenerateBlogApiTests(TestCase):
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
        response = self.post_payload({"link": "https://www.youtube.com/watch?v=abc"})
        self.assertEqual(response.status_code, 401)

    @patch("blog_generator.views.generate_blog_from_youtube")
    def test_success_saves_blog(self, mock_pipeline):
        mock_pipeline.return_value = ("A Great Video", "Paragraph one.\n\nParagraph two.")
        response = self.post_payload({"link": "https://www.youtube.com/watch?v=abc"})

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["title"], "A Great Video")
        self.assertIn("Paragraph one.", data["content"])

        blog = Blog.objects.get()
        self.assertEqual(blog.user, self.user)
        self.assertEqual(blog.youtube_title, "A Great Video")
        self.assertEqual(blog.youtube_link, "https://www.youtube.com/watch?v=abc")
        mock_pipeline.assert_called_once_with("https://www.youtube.com/watch?v=abc")

    @patch("blog_generator.views.generate_blog_from_youtube")
    def test_pipeline_failure_returns_error_and_saves_nothing(self, mock_pipeline):
        mock_pipeline.side_effect = GenerationError("Transcription failed. Please try again later.")
        response = self.post_payload({"link": "https://www.youtube.com/watch?v=abc"})

        self.assertEqual(response.status_code, 500)
        self.assertIn("error", response.json())
        self.assertEqual(Blog.objects.count(), 0)


class ServiceTests(TestCase):
    def test_missing_openai_key_raises_generation_error(self):
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(GenerationError):
                generate_blog_from_transcription("some transcript")


class BlogModelTests(TestCase):
    def test_str_uses_title_when_available(self):
        user = create_user()
        blog = Blog.objects.create(
            user=user, youtube_title="Hello", youtube_link="https://www.youtube.com/watch?v=1", content="x"
        )
        self.assertEqual(str(blog), "Hello")

    def test_str_falls_back_to_id(self):
        user = create_user()
        blog = Blog.objects.create(user=user, youtube_link="https://www.youtube.com/watch?v=1", content="x")
        self.assertEqual(str(blog), f"Blog #{blog.pk}")
