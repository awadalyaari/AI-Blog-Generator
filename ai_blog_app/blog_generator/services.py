"""Integrations with external services: YouTube captions/download, transcription, LLM generation."""

import logging
import os
import re
from pathlib import Path
from uuid import uuid4

import assemblyai as aai
import yt_dlp
from django.conf import settings
from openai import OpenAI
from youtube_transcript_api import YouTubeTranscriptApi

logger = logging.getLogger(__name__)

YOUTUBE_ID_RE = re.compile(r"(?:v=|/shorts/|/embed/|youtu\.be/)([0-9A-Za-z_-]{11})")


class GenerationError(Exception):
    """A blog-generation failure whose message is safe to show to the end user."""

    def __init__(self, message: str, status: int = 500):
        super().__init__(message)
        self.status = status


def extract_video_id(link: str) -> str | None:
    """Pull the 11-character video id out of common YouTube URL shapes."""
    match = YOUTUBE_ID_RE.search(link)
    return match.group(1) if match else None


def fetch_youtube_transcript(link: str) -> str | None:
    """Fetch existing captions for a video — free and instant when available.

    Tries English captions first, then any language the video offers. Returns
    ``None`` when the video has no usable captions (the caller falls back to
    downloading the audio and paying for transcription).
    """
    video_id = extract_video_id(link)
    if not video_id:
        return None
    try:
        api = YouTubeTranscriptApi()
        try:
            fetched = api.fetch(video_id, languages=["en", "en-US", "en-GB"])
        except Exception:
            transcript_list = api.list(video_id)
            fetched = next(iter(transcript_list)).fetch()
        return " ".join(snippet.text for snippet in fetched).strip()
    except Exception:
        logger.info("No captions available for %s; falling back to transcription", link)
        return None


def fetch_video_title(link: str) -> str:
    """Fetch just the video title via a metadata request (no download)."""
    ydl_opts = {"quiet": True, "no_warnings": True, "noplaylist": True}
    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(link, download=False)
            return info.get("title") or ""
    except yt_dlp.utils.DownloadError:
        return ""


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
            "Could not process that YouTube link. Double-check the link and try again.",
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
        "not a YouTube video. Format the article in Markdown: a single # title at the top, "
        "clear paragraphs, and sub-headings or lists where they help. Do not output raw HTML."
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


def _transcribe_via_download(link: str) -> tuple[str, str]:
    """Fallback path: download the audio, transcribe it with AssemblyAI."""
    audio_path, video_title = download_audio(link)
    try:
        transcription = transcribe_audio(audio_path)
    finally:
        audio_path.unlink(missing_ok=True)
    return transcription, video_title


def generate_blog_from_youtube(link: str) -> tuple[str, str]:
    """Run the full pipeline for one video; returns ``(video_title, article_text)``.

    Captions are used when the video has them (free, no download). Otherwise the
    audio is downloaded and sent to AssemblyAI; the temporary file is always
    cleaned up.
    """
    transcription = fetch_youtube_transcript(link)
    if transcription:
        video_title = fetch_video_title(link)
    else:
        transcription, video_title = _transcribe_via_download(link)
    article = generate_blog_from_transcription(transcription)
    return video_title, article
