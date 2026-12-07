from .base import *  # noqa: F403
from .base import INSTALLED_APPS, MIDDLEWARE, SECRET_KEY, STORAGES, env

SECRET_KEY = SECRET_KEY or "dev-only-insecure-key-do-not-use-in-production"

DEBUG = env.bool("DEBUG", default=True)
ALLOWED_HOSTS = env.list("ALLOWED_HOSTS", default=["localhost", "127.0.0.1"])

INTERNAL_IPS = ["127.0.0.1"]
try:  # the toolbar comes with requirements-dev.txt; a plain quick start runs without it
    import debug_toolbar  # noqa: F401

    TOOLBAR_INSTALLED = True
except ImportError:
    TOOLBAR_INSTALLED = False
if TOOLBAR_INSTALLED and env.bool("DEBUG_TOOLBAR", default=True):
    INSTALLED_APPS += ["debug_toolbar"]
    # right after GZip: the toolbar must see the page before it is compressed
    MIDDLEWARE.insert(
        MIDDLEWARE.index("django.middleware.gzip.GZipMiddleware") + 1,
        "debug_toolbar.middleware.DebugToolbarMiddleware",
    )
    DEBUG_TOOLBAR_CONFIG = {"SHOW_COLLAPSED": True}

# No manifest in dev, so missing collectstatic never breaks runserver.
STORAGES["staticfiles"] = {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"}

# /styleguide/devices/ shows pages in phone/tablet iframes; production keeps DENY.
X_FRAME_OPTIONS = "SAMEORIGIN"
