from django.conf import settings
from django.http import HttpRequest

from .navigation import build_nav, safe_reverse


def site(request: HttpRequest) -> dict:
    """Values every template needs. The next-event strip joins here in stage 4."""
    match = getattr(request, "resolver_match", None)
    return {
        "SITE_NAME": settings.SITE_NAME,
        "main_nav": build_nav(match.view_name if match else None),
        "auth_urls": {
            "login": safe_reverse("accounts:login"),
            "signup": safe_reverse("accounts:signup"),
        },
    }
