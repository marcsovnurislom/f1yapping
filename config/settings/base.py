"""Base settings shared by every environment. Everything secret or host-specific comes from env."""

from pathlib import Path

import environ
from django.utils.translation import gettext_lazy as _

from .media import media_storage

BASE_DIR = Path(__file__).resolve().parent.parent.parent

env = environ.Env()
environ.Env.read_env(BASE_DIR / ".env", overwrite=False)

SECRET_KEY = env("SECRET_KEY", default="")  # required in prod, see prod.py
DEBUG = env.bool("DEBUG", default=False)
ALLOWED_HOSTS = env.list("ALLOWED_HOSTS", default=[])
CSRF_TRUSTED_ORIGINS = env.list("CSRF_TRUSTED_ORIGINS", default=[])

DJANGO_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "whitenoise.runserver_nostatic",
    "django.contrib.staticfiles",
    "django.contrib.sitemaps",
    "django.forms",  # lets templates/django/forms/* override form rendering
]
THIRD_PARTY_APPS = [
    "django_htmx",
    "django_tailwind_cli",
    "axes",
]
LOCAL_APPS = [
    "core",
    "accounts",
    "f1data",
    "standings",
    "schedule",
    "news",
    "predictions",
]
INSTALLED_APPS = DJANGO_APPS + THIRD_PARTY_APPS + LOCAL_APPS

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    # compresses pages; above every middleware that edits the body. CSRF tokens are masked per
    # request, which is Django's answer to BREACH.
    "django.middleware.gzip.GZipMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.locale.LocaleMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "django_htmx.middleware.HtmxMiddleware",
    "core.seo.ShareMetaMiddleware",  # og:/twitter: tags from the page's own title and description
    "axes.middleware.AxesMiddleware",  # last: it turns a lockout into the "locked" page
]

FORM_RENDERER = "django.forms.renderers.TemplatesSetting"

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "django.template.context_processors.i18n",
                "core.context_processors.site",
                "core.seo.context",
            ],
        },
    },
]

# Database: DATABASE_URL decides (postgres://… or sqlite:///…).
DATABASES = {"default": env.db("DATABASE_URL", default=f"sqlite:///{BASE_DIR / 'db.sqlite3'}")}
DATABASES["default"]["CONN_MAX_AGE"] = env.int("CONN_MAX_AGE", default=60)
DATABASES["default"]["CONN_HEALTH_CHECKS"] = True  # a sleeping Neon drops idle connections
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

AUTH_USER_MODEL = "accounts.User"
AUTHENTICATION_BACKENDS = [
    "axes.backends.AxesStandaloneBackend",  # first: refuses a locked-out login before checking it
    "django.contrib.auth.backends.ModelBackend",
]
LOGIN_URL = "accounts:login"
LOGIN_REDIRECT_URL = "core:home"

# django-axes: 5 wrong passwords for one login from one address = 1 hour pause.
AXES_FAILURE_LIMIT = env.int("AXES_FAILURE_LIMIT", default=5)
AXES_COOLOFF_TIME = 1  # hours
AXES_LOCKOUT_PARAMETERS = [["username", "ip_address"]]
AXES_RESET_ON_SUCCESS = True
AXES_LOCKOUT_CALLABLE = "accounts.views.locked"
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# i18n: UI in RU and EN, URLs prefixed with the language (/ru/…, /en/…).
LANGUAGE_CODE = "ru"
LANGUAGES = [("ru", _("Русский")), ("en", _("English"))]
LOCALE_PATHS = [BASE_DIR / "locale"]
USE_I18N = True
TIME_ZONE = "UTC"  # everything stored in UTC; the browser converts to the viewer's zone
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_DIRS = [BASE_DIR / "static"]
# Put the CSS into each page instead of linking it: one round trip less before the first paint.
INLINE_CSS = env.bool("INLINE_CSS", default=False)
MEDIA_BACKEND = env("MEDIA_BACKEND", default="local")  # local | s3 (Cloudflare R2), see media.py
_media_storage, _media_url = media_storage(MEDIA_BACKEND, env)
STORAGES = {
    "default": _media_storage,
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"},
}
MEDIA_URL = _media_url or "/media/"
MEDIA_ROOT = BASE_DIR / "media"
SERVE_MEDIA = env.bool("SERVE_MEDIA", default=False)  # let Django serve uploads with DEBUG=False

# Tailwind standalone CLI (no Node): css source and output inside static/.
TAILWIND_CLI_SRC_CSS = "assets/css/source.css"
TAILWIND_CLI_DIST_CSS = "css/site.css"

SITE_NAME = "F(1Y)apping"
# The public address, for canonical links, the sitemap, RSS and Telegram posts
# (e.g. https://f1yapping.example). Empty = the host of the current request.
SITE_URL = env("SITE_URL", default="")

# Telegram autoposting: both empty = off. The bot must be an admin of the channel.
TELEGRAM_BOT_TOKEN = env("TELEGRAM_BOT_TOKEN", default="")
TELEGRAM_CHAT_ID = env("TELEGRAM_CHAT_ID", default="")  # @channelname or -100…

# News uploads: covers and pictures in articles.
NEWS_UPLOAD_MAX_BYTES = 10 * 1024 * 1024
NEWS_COVER_WIDTHS = (1600, 800, 400)
NEWS_COMMENT_PAUSE_SECONDS = 20  # one comment per 20 s per user
NEWS_COMMENTS_PER_HOUR = 30
