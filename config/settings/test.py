from .base import *  # noqa: F403
from .base import MIDDLEWARE, STORAGES

SECRET_KEY = "test-only-key"
DEBUG = False
ALLOWED_HOSTS = ["testserver", "localhost"]
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]  # fast tests
STORAGES["staticfiles"] = {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"}
# whitenoise only serves collected static files; tests never collect them.
MIDDLEWARE = [m for m in MIDDLEWARE if "whitenoise" not in m]
