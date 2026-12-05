from django.contrib import admin

from .models import Blog, GenerationJob


@admin.register(Blog)
class BlogAdmin(admin.ModelAdmin):
    list_display = ("youtube_title", "user", "created_at")
    list_filter = ("created_at",)
    search_fields = ("youtube_title", "content", "user__username")
    readonly_fields = ("created_at", "updated_at")


@admin.register(GenerationJob)
class GenerationJobAdmin(admin.ModelAdmin):
    list_display = ("id", "user", "status", "youtube_link", "created_at")
    list_filter = ("status", "created_at")
    search_fields = ("user__username", "youtube_link")
    readonly_fields = ("created_at", "updated_at", "error_message")
