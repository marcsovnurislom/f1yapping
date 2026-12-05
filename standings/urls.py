from django.urls import path

from . import views

app_name = "standings"

urlpatterns = [
    path("standings/f1/", views.table, {"kind": "f1"}, name="f1"),
    path("standings/f15/", views.table, {"kind": "f15"}, name="f15"),
    path("lab/", views.lab, name="lab"),
    path("lab/og.png", views.lab_og, name="lab_og"),
    path("drivers/<slug:api_id>/", views.driver, name="driver"),
    path("teams/<slug:api_id>/", views.team, name="team"),
]
