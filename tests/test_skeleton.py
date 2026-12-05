import importlib

import pytest
from django.contrib.auth import get_user_model
from django.core.exceptions import ImproperlyConfigured
from django.urls import reverse
from django.utils import translation

from accounts.models import User


def test_root_redirects_to_language_prefix(client, db):  # the 404 page behind the redirect reads the db
    response = client.get("/")
    assert response.status_code == 302
    assert response.url in ("/ru/", "/en/")


@pytest.mark.parametrize(
    ("lang", "expected"),
    [
        ("ru", "Мы не связаны с Formula 1, FOM и FIA."),
        ("en", "Not affiliated with Formula 1, FOM or the FIA."),
    ],
)
@pytest.mark.django_db
def test_home_renders_in_both_languages(client, lang, expected):
    with translation.override(lang):
        url = reverse("core:home")
    response = client.get(url)
    assert response.status_code == 200
    html = response.content.decode()
    assert f'<html lang="{lang}">' in html
    assert expected in html


def test_language_switch_keeps_page(client):
    response = client.post(reverse("set_language"), {"language": "en", "next": "/ru/"})
    assert response.status_code == 302
    assert response.url == "/en/"


def test_custom_user_model_is_used():
    assert get_user_model() is User


@pytest.mark.django_db
def test_user_can_be_created_with_username_and_password():
    user = User.objects.create_user(username="lando", password="box-box-12345")
    assert user.check_password("box-box-12345")


def test_prod_settings_refuse_empty_secret_key(monkeypatch):
    monkeypatch.setenv("SECRET_KEY", "")
    import config.settings.base as base

    importlib.reload(base)
    with pytest.raises(ImproperlyConfigured):
        importlib.import_module("config.settings.prod")
