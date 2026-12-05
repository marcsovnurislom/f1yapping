"""Search engines and share cards: canonical URLs, hreflang, Open Graph / Twitter tags.

Every page already has one <title> and one meta description (the base template's blocks).
`ShareMetaMiddleware` copies them into og:/twitter: tags when the page did not set its own, so
there is one source of truth per page and no page is ever shared without a card.
"""

from __future__ import annotations

import html
import re

from django.conf import settings
from django.templatetags.static import static
from django.urls import reverse, translate_url
from django.utils import translation

KEEP_PARAMS = ("page",)  # query parameters that make a different page; the rest are views of one


def absolute(request, path: str) -> str:
    """Absolute URL on the public site (SITE_URL in production, the request's host otherwise)."""
    base = getattr(settings, "SITE_URL", "") or f"{request.scheme}://{request.get_host()}"
    return base.rstrip("/") + "/" + path.lstrip("/")


def context(request) -> dict:
    """Template context: canonical, the language versions, the RSS feed, the default picture."""
    if not hasattr(request, "path"):
        return {}
    query = "&".join(
        f"{k}={value}" for k in KEEP_PARAMS if (value := request.GET.get(k, "")).isdigit() and value != "1"
    )
    path = request.path + (f"?{query}" if query else "")
    current = translation.get_language() or settings.LANGUAGE_CODE
    alternates = [
        {"lang": code, "url": absolute(request, translate_url(request.path, code))}
        for code, _name in settings.LANGUAGES
    ]
    default = next((a["url"] for a in alternates if a["lang"] == settings.LANGUAGE_CODE), "")
    image = "img/og-default-en.png" if current == "en" else "img/og-default.png"
    return {
        "seo": {
            "canonical": absolute(request, path),
            "alternates": alternates,
            "x_default": default,
            "locale": "en_US" if current == "en" else "ru_RU",
            "image": absolute(request, static(image)),
            "rss": absolute(request, reverse("news:rss")),
        }
    }


# ---------- share tags from <title> and the description ----------

TITLE = re.compile(r"<title>(.*?)</title>", re.S)
DESCRIPTION = re.compile(r'<meta name="description" content="(.*?)">', re.S)
HEAD_END = "</head>"


def share_tags(page: str, site_name: str) -> str:
    """og:title / og:description / twitter:* for a page that has not set them itself."""
    title = TITLE.search(page)
    description = DESCRIPTION.search(page)
    tags = []
    if title and 'property="og:title"' not in page:
        text = title.group(1).strip()
        suffix = f" · {html.escape(site_name)}"
        text = text[: -len(suffix)] if text.endswith(suffix) and text != suffix.strip(" ·") else text
        tags += [
            f'<meta property="og:title" content="{text}">',
            f'<meta name="twitter:title" content="{text}">',
        ]
    if description and 'property="og:description"' not in page:
        text = description.group(1).strip()
        tags += [
            f'<meta property="og:description" content="{text}">',
            f'<meta name="twitter:description" content="{text}">',
        ]
    return "\n  ".join(tags)


class ShareMetaMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if (
            response.status_code == 200
            and not getattr(response, "streaming", False)
            and response.get("Content-Type", "").startswith("text/html")
            and not getattr(request, "htmx", False)
        ):
            page = response.content.decode(response.charset or "utf-8")
            tags = share_tags(page, settings.SITE_NAME)
            if tags and HEAD_END in page:
                page = page.replace(HEAD_END, f"  {tags}\n{HEAD_END}", 1)
                response.content = page.encode(response.charset or "utf-8")
                if response.has_header("Content-Length"):
                    response["Content-Length"] = str(len(response.content))
        return response
