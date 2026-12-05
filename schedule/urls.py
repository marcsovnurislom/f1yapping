from django.urls import path

from . import views

app_name = "schedule"

urlpatterns = [
    path("schedule/", views.index, name="index"),
    path("schedule/past/", views.past, name="past"),
    path("schedule/<int:season>/<int:number>/", views.round_detail, name="round"),
]
