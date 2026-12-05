from .base import *  # noqa: F403
from .base import INSTALLED_APPS, MIDDLEWARE, SECRET_KEY, STORAGES, env

SECRET_KEY = SECRET_KEY or "dev-only-insecure-key-do-not-use-in-production"

DEBUG = env.bool("DEBUG", default=True)
ALLOWED_HOSTS = env.list("ALLOWED_HOSTS", default=["localhost", "127.0.0.1"])

INTERNAL_IPS = ["127.0.0.1"]
if env.bool("DEBUG_TOOLBAR", default=True):
    INSTALLED_APPS += ["debug_toolbar"]
    MIDDLEWARE.insert(0, "debug_toolbar.middleware.DebugToolbarMiddleware")
    DEBUG_TOOLBAR_CONFIG = {"SHOW_COLLAPSED": True}

# No manifest in dev, so missing collectstatic never breaks runserver.
STORAGES["staticfiles"] = {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"}

# /styleguide/devices/ shows pages in phone/tablet iframes; production keeps DENY.
X_FRAME_OPTIONS = "SAMEORIGIN"
