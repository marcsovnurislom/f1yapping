from django.urls import path

from . import views

app_name = "core"

urlpatterns = [
    path("", views.home, name="home"),
    path("soon/<slug:section>/", views.soon, name="soon"),
    path("styleguide/", views.styleguide, name="styleguide"),
    path("styleguide/concepts/<slug:name>/", views.concept, name="concept"),
    path("styleguide/devices/", views.styleguide_devices, name="styleguide_devices"),
]
