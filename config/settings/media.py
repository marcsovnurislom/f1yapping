"""Where uploads (covers, pictures in articles) live, chosen by MEDIA_BACKEND.

- local (default): MEDIA_ROOT on this machine. Fine for development and for a VPS with a disk.
- s3: any S3-compatible bucket; written for Cloudflare R2. A free host's disk is wiped on every
  deploy, so production uploads must go to a bucket. Needs requirements-prod.txt (django-storages).
"""

from __future__ import annotations

from django.core.exceptions import ImproperlyConfigured

LOCAL = {"BACKEND": "django.core.files.storage.FileSystemStorage"}
S3_REQUIRED = ("MEDIA_BUCKET", "MEDIA_ENDPOINT_URL", "MEDIA_ACCESS_KEY_ID", "MEDIA_SECRET_ACCESS_KEY")


def media_storage(backend: str, env) -> tuple[dict, str | None]:
    """(STORAGES["default"], MEDIA_URL or None to keep the default /media/)."""
    backend = (backend or "local").lower()
    if backend == "local":
        return LOCAL, None
    if backend != "s3":
        raise ImproperlyConfigured(f"MEDIA_BACKEND must be 'local' or 's3', not {backend!r}")
    missing = [name for name in S3_REQUIRED if not env(name, default="")]
    if missing:
        raise ImproperlyConfigured(f"MEDIA_BACKEND=s3 needs {', '.join(missing)}")
    public_url = env("MEDIA_PUBLIC_URL", default="").rstrip("/")  # https://pub-….r2.dev or own domain
    if not public_url:
        raise ImproperlyConfigured("MEDIA_BACKEND=s3 needs MEDIA_PUBLIC_URL (the bucket's public address)")
    domain = public_url.split("://", 1)[-1]
    options = {
        "bucket_name": env("MEDIA_BUCKET"),
        "endpoint_url": env("MEDIA_ENDPOINT_URL"),
        "access_key": env("MEDIA_ACCESS_KEY_ID"),
        "secret_key": env("MEDIA_SECRET_ACCESS_KEY"),
        "region_name": env("MEDIA_REGION", default="auto"),
        "signature_version": "s3v4",
        "custom_domain": domain,  # links point at the public address, not the API endpoint
        "url_protocol": "https:" if public_url.startswith("https") else "http:",
        "querystring_auth": False,  # public files, plain links
        "default_acl": None,  # R2 has no ACLs; the bucket itself is public
        "file_overwrite": False,
        "location": "media",
        # every upload gets a new name, so browsers may keep files for a year
        "object_parameters": {"CacheControl": "public, max-age=31536000, immutable"},
    }
    return {"BACKEND": "storages.backends.s3.S3Storage", "OPTIONS": options}, f"{public_url}/media/"
