from django.conf import settings
from django.http import HttpRequest

from accounts.roles import is_admin, is_author
from f1data.selectors import next_event

from .navigation import build_nav, link


def site(request: HttpRequest) -> dict:
    """Values every template needs."""
    match = getattr(request, "resolver_match", None)
    section = match.kwargs.get("section") if match else None
    return {
        "SITE_NAME": settings.SITE_NAME,
        "main_nav": build_nav(match.view_name if match else None, section),
        "auth_urls": {"login": link("accounts:login", "login"), "signup": link("accounts:signup", "login")},
        "roles": {"author": is_author(request.user), "admin": is_admin(request.user)}
        if getattr(request, "user", None) and request.user.is_authenticated
        else {},
        "search_url": link("news:search", "search"),
        "next_event": lambda: next_event(),  # evaluated only by templates that show the strip
    }
