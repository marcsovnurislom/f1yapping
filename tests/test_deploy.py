"""Stage 10: media storage choice, demo content on a public site, deploy files that must stay valid."""

import io
from pathlib import Path

import pytest
import yaml
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.core.management import call_command

from accounts.models import User
from config.settings.media import LOCAL, media_storage
from news.models import Article

ROOT = Path(settings.BASE_DIR)

R2 = {
    "MEDIA_BUCKET": "f1yapping",
    "MEDIA_ENDPOINT_URL": "https://0123abcd.r2.cloudflarestorage.com",
    "MEDIA_ACCESS_KEY_ID": "key-id",
    "MEDIA_SECRET_ACCESS_KEY": "secret",
    "MEDIA_PUBLIC_URL": "https://pub-0123.r2.dev/",
}


def fake_env(values: dict):
    def env(name, default=None):
        return values.get(name, default)

    return env


# ---------- MEDIA_BACKEND ----------


def test_local_media_is_the_default():
    assert media_storage("", fake_env({})) == (LOCAL, None)
    assert media_storage("local", fake_env({})) == (LOCAL, None)


def test_s3_media_for_r2():
    storage, url = media_storage("s3", fake_env(R2))
    options = storage["OPTIONS"]
    assert storage["BACKEND"] == "storages.backends.s3.S3Storage"
    assert url == "https://pub-0123.r2.dev/media/"
    assert options["custom_domain"] == "pub-0123.r2.dev"
    assert options["region_name"] == "auto" and options["default_acl"] is None
    assert options["querystring_auth"] is False and options["file_overwrite"] is False


def test_s3_links_point_at_the_public_address():
    pytest.importorskip("storages")
    from storages.backends.s3 import S3Storage

    storage, _url = media_storage("s3", fake_env(R2))
    s3 = S3Storage(**storage["OPTIONS"])  # building a link needs no network
    assert s3.url("news/covers/1-800.webp") == "https://pub-0123.r2.dev/media/news/covers/1-800.webp"


@pytest.mark.parametrize("missing", ["MEDIA_BUCKET", "MEDIA_SECRET_ACCESS_KEY", "MEDIA_PUBLIC_URL"])
def test_s3_without_its_settings_refuses_to_start(missing):
    values = {k: v for k, v in R2.items() if k != missing}
    with pytest.raises(ImproperlyConfigured, match=missing):
        media_storage("s3", fake_env(values))


def test_unknown_media_backend_refuses_to_start():
    with pytest.raises(ImproperlyConfigured):
        media_storage("ftp", fake_env({}))


# ---------- demo content on a public site ----------


def test_forced_demo_on_a_public_site_has_no_usable_passwords(db, settings, tmp_path):
    settings.DEBUG = False
    settings.MEDIA_ROOT = tmp_path / "media"
    out = io.StringIO()
    call_command("seed_demo", "--force", stdout=out)
    assert Article.objects.filter(is_demo=True).count() == 14
    for name in ("admin", "author", "reader"):
        assert not User.objects.get(username=name).has_usable_password()
    assert "f1yapping-admin" not in out.getvalue()


# ---------- deploy files ----------


def test_render_blueprint_keeps_secrets_out_of_the_repo():
    blueprint = yaml.safe_load((ROOT / "render.yaml").read_text(encoding="utf-8"))
    web = blueprint["services"][0]
    assert web["runtime"] == "docker" and web["plan"] == "free"
    env = {item["key"]: item for item in web["envVars"]}
    assert env["SECRET_KEY"].get("generateValue") is True
    secrets = ("DATABASE_URL", "MEDIA_SECRET_ACCESS_KEY", "DJANGO_SUPERUSER_PASSWORD", "TELEGRAM_BOT_TOKEN")
    for secret in secrets:
        assert env[secret].get("sync") is False and "value" not in env[secret], secret
    assert env["DJANGO_SETTINGS_MODULE"]["value"] == "config.settings.prod"


def test_cron_runs_the_scheduler_once_and_waits_for_a_database():
    workflow = yaml.safe_load((ROOT / ".github" / "workflows" / "cron.yml").read_text(encoding="utf-8"))
    triggers = workflow[True]  # YAML reads the key `on` as True
    assert triggers["schedule"] and "workflow_dispatch" in triggers
    steps = workflow["jobs"]["tick"]["steps"]
    assert any("run_scheduler --once" in step.get("run", "") for step in steps)
    assert "DATABASE_URL" in steps[0]["run"]


def test_container_start_script_and_image():
    start = (ROOT / "scripts" / "start-web.sh").read_text(encoding="utf-8")
    assert "migrate --noinput" in start and "exec gunicorn config.wsgi" in start
    assert "seed_demo --force" in start and "quickstart" in start
    dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    assert "requirements-prod.txt" in dockerfile and "collectstatic" in dockerfile
    assert "USER app" in dockerfile
    ignored = (ROOT / ".dockerignore").read_text(encoding="utf-8").split()
    assert ".env" in ignored and "db.sqlite3" in ignored
