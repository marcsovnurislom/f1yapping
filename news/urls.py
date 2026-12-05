from django.urls import path

from . import views
from .feeds import rss

app_name = "news"

urlpatterns = [
    path("news/", views.article_list, name="list"),
    path("news/search/", views.search, name="search"),
    path("news/rss/", rss, name="rss"),
    path("authors/<str:username>/", views.author, name="author"),
    path("news/write/", views.write, name="write"),
    path("news/mine/", views.mine, name="mine"),
    path("news/images/", views.upload_image, name="upload_image"),
    path("news/comments/<int:pk>/edit/", views.comment_edit, name="comment_edit"),
    path("news/comments/<int:pk>/delete/", views.comment_delete, name="comment_delete"),
    path("news/comments/<int:pk>/hide/", views.comment_hide, name="comment_hide"),
    path("news/<slug:slug>/", views.detail, name="detail"),
    path("news/<slug:slug>/edit/", views.edit, name="edit"),
    path("news/<slug:slug>/archive/", views.archive, name="archive"),
    path("news/<slug:slug>/react/", views.react, name="react"),
    path("news/<slug:slug>/comments/", views.comment_create, name="comment_create"),
]
