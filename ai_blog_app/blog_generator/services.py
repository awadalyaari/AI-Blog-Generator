"""Integrations with external services: YouTube download, transcription, LLM generation."""

import os
from pathlib import Path
from uuid import uuid4

import assemblyai as aai
import yt_dlp
from django.conf import settings
from openai import OpenAI


class GenerationError(Exception):
    """A blog-generation failure whose message is safe to show to the end user."""

    def __init__(self, message: str, status: int = 500):
        super().__init__(message)
        self.status = status


def download_audio(link: str) -> tuple[Path, str]:
    """Download the audio track for a YouTube video.

    Returns an ``(audio_path, video_title)`` tuple. Raises ``GenerationError``
    when the video cannot be downloaded.
    """
    settings.MEDIA_ROOT.mkdir(parents=True, exist_ok=True)
    output_template = settings.MEDIA_ROOT / f"{uuid4().hex}.%(ext)s"
    ydl_opts = {
        "format": "bestaudio/best",
        "outtmpl": str(output_template),
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
    }
    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(link, download=True)
            audio_path = Path(ydl.prepare_filename(info))
    except yt_dlp.utils.DownloadError as exc:
        raise GenerationError(
            "Could not download audio from that YouTube link. Double-check the link and try again.",
            status=400,
        ) from exc
    return audio_path, info.get("title") or ""


def transcribe_audio(audio_path: Path) -> str:
    """Transcribe an audio file with AssemblyAI."""
    api_key = os.environ.get("ASSEMBLYAI_API_KEY")
    if not api_key:
        raise GenerationError("ASSEMBLYAI_API_KEY is not configured on the server.")
    aai.settings.api_key = api_key
    try:
        transcript = aai.Transcriber().transcribe(str(audio_path))
    except Exception as exc:
        raise GenerationError("Transcription failed. Please try again later.") from exc
    if not getattr(transcript, "text", None):
        raise GenerationError("Transcription failed. Please try again later.")
    return transcript.text


def generate_blog_from_transcription(transcription: str) -> str:
    """Turn a transcript into a blog article with the OpenAI API."""
    api_key = os.environ.get("OPENAI_API_KEY")
    if not api_key:
        raise GenerationError("OPENAI_API_KEY is not configured on the server.")
    client = OpenAI(api_key=api_key)
    model = os.environ.get("OPENAI_MODEL", "gpt-4o-mini")
    prompt = (
        "Based on the following transcript from a YouTube video, write a comprehensive "
        "blog article based on the transcript. Make it read like a proper blog article, "
        "not a YouTube video. Write plain prose in clear paragraphs (no markdown syntax)."
        f"\n\nTranscript:\n{transcription}\n\nArticle:"
    )
    try:
        response = client.chat.completions.create(
            model=model,
            messages=[
                {
                    "role": "system",
                    "content": "You are a professional blog writer who produces engaging, well-structured articles.",
                },
                {"role": "user", "content": prompt},
            ],
            max_tokens=2000,
            temperature=0.7,
        )
    except Exception as exc:
        raise GenerationError("Failed to generate the blog article. Please try again later.") from exc
    content = (response.choices[0].message.content or "").strip()
    if not content:
        raise GenerationError("The AI returned an empty article. Please try again.")
    return content


def generate_blog_from_youtube(link: str) -> tuple[str, str]:
    """Run the full pipeline for one video; returns ``(video_title, article_text)``.

    The temporary audio file is always cleaned up, even when a later step fails.
    """
    audio_path: Path | None = None
    try:
        audio_path, video_title = download_audio(link)
        transcription = transcribe_audio(audio_path)
        article = generate_blog_from_transcription(transcription)
    finally:
        if audio_path is not None:
            audio_path.unlink(missing_ok=True)
    return video_title, article
