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
