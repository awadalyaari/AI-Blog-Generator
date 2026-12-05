from django.urls import path

from . import views

urlpatterns = [
    path("", views.index, name="index"),
    path("login/", views.user_login, name="login"),
    path("signup/", views.user_signup, name="signup"),
    path("logout/", views.user_logout, name="logout"),
    path("blogs/", views.all_blogs, name="all_blogs"),
    path("blogs/<int:blog_id>/", views.blog_details, name="blog_details"),
    path("generate-blog/", views.generate_blog, name="generate_blog"),
    path("generate-blog/<int:job_id>/status/", views.generate_blog_status, name="generate_blog_status"),
]
