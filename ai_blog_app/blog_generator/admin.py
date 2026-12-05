from django.contrib import admin

from .models import Blog


@admin.register(Blog)
class BlogAdmin(admin.ModelAdmin):
    list_display = ("youtube_title", "user", "created_at")
    list_filter = ("created_at",)
    search_fields = ("youtube_title", "content", "user__username")
    readonly_fields = ("created_at", "updated_at")
