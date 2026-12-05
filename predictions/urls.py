from django.urls import path

from . import views

app_name = "predictions"

urlpatterns = [
    path("predict/", views.index, name="index"),
    path("predict/submit/", views.submit, name="submit"),
    path("predict/table/", views.table, name="table"),
    path("predict/table/<int:season>/", views.table, name="table_season"),
    path("predict/<int:season>/<int:number>/", views.round_page, name="round"),
    path("predict/u/<str:username>/", views.profile, name="profile"),
]
