"""Background execution of blog-generation jobs.

The pipeline can take minutes, so generation runs on a daemon thread and the
frontend polls the job status endpoint. The thread uses its own database
connection (Django hands each thread a fresh one); ``close_old_connections``
keeps that connection lifecycle tidy. If you outgrow thread-based workers,
swap this module for a Celery/Django-Q task without touching the views.
"""

import logging
import threading

from django.db import close_old_connections

from .models import Blog, GenerationJob
from .services import GenerationError, generate_blog_from_youtube

logger = logging.getLogger(__name__)


def run_generation_job(job_id: int) -> None:
    """Run one generation job to completion and persist the outcome."""
    close_old_connections()
    try:
        job = GenerationJob.objects.get(pk=job_id)
    except GenerationJob.DoesNotExist:
        logger.warning("Generation job %s no longer exists", job_id)
        return

    job.status = GenerationJob.Status.PROCESSING
    job.save(update_fields=["status", "updated_at"])

    try:
        video_title, article = generate_blog_from_youtube(job.youtube_link)
        blog = Blog.objects.create(
            user=job.user,
            youtube_title=video_title,
            youtube_link=job.youtube_link,
            content=article,
        )
        job.blog = blog
        job.status = GenerationJob.Status.COMPLETED
    except GenerationError as exc:
        logger.info("Generation job %s failed: %s", job_id, exc)
        job.status = GenerationJob.Status.FAILED
        job.error_message = str(exc)
    except Exception:
        logger.exception("Generation job %s crashed unexpectedly", job_id)
        job.status = GenerationJob.Status.FAILED
        job.error_message = "Something went wrong. Please try again later."
    finally:
        job.save(update_fields=["status", "error_message", "blog", "updated_at"])
        close_old_connections()


def start_generation_job(job_id: int) -> threading.Thread:
    """Kick off ``run_generation_job`` on a daemon thread."""
    thread = threading.Thread(
        target=run_generation_job,
        args=(job_id,),
        name=f"generation-job-{job_id}",
        daemon=True,
    )
    thread.start()
    return thread
