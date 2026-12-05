from django.conf import settings
from django.db import models


class Blog(models.Model):
    """A blog article generated from a YouTube video transcript."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="blogs",
    )
    youtube_title = models.CharField(max_length=255, blank=True)
    youtube_link = models.URLField(max_length=500)
    content = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return self.youtube_title or f"Blog #{self.pk}"


class GenerationJob(models.Model):
    """Tracks one blog-generation run so the request returns immediately.

    The pipeline (captions/download → transcription → LLM) can take minutes for
    long videos, so the POST endpoint creates a job, a worker thread runs the
    pipeline in the background, and the frontend polls for status updates.
    """

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        PROCESSING = "processing", "Processing"
        COMPLETED = "completed", "Completed"
        FAILED = "failed", "Failed"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="generation_jobs",
    )
    youtube_link = models.URLField(max_length=500)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING, db_index=True)
    error_message = models.TextField(blank=True, default="")
    blog = models.OneToOneField(
        Blog,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="generation_job",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"Job #{self.pk} ({self.status}) for {self.user.username}"
