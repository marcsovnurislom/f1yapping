"""`{% stylesheets %}`: the site's CSS, linked in development and inlined in production.

Two render-blocking stylesheets cost a phone on a slow network two more round trips before the
first paint. In production (INLINE_CSS=True) the collected, hashed files are read once per process
and put into a <style> block; their relative url("../fonts/...") references become absolute.
If a file cannot be read, the tag falls back to an ordinary <link>.
"""

import re
from functools import cache
from pathlib import Path

from django import template
from django.conf import settings
from django.contrib.staticfiles import finders
from django.contrib.staticfiles.storage import staticfiles_storage
from django.templatetags.static import static
from django.utils.html import format_html
from django.utils.safestring import mark_safe

register = template.Library()

SHEETS = ("css/site.css", "css/sborka.css")
_RELATIVE = re.compile(r"""url\((["']?)\.\./""")


@cache
def _inline(name: str) -> str | None:
    try:
        hashed = getattr(staticfiles_storage, "stored_name", None)  # Manifest storage in production
        stored = hashed(name) if hashed else name
        with staticfiles_storage.open(stored) as fh:
            css = fh.read().decode("utf-8")
    except (OSError, ValueError):
        source = finders.find(name)  # not collected (development, tests): the file in static/
        if not source:
            return None
        css = Path(source).read_text(encoding="utf-8")
    base = settings.STATIC_URL.rstrip("/") + "/"
    css = _RELATIVE.sub(lambda m: f"url({m.group(1)}{base}", css)
    return css.replace("</", "<\\/")  # a stylesheet never needs to close the <style> element


@register.simple_tag
def stylesheets() -> str:
    parts = []
    for name in SHEETS:
        css = _inline(name) if getattr(settings, "INLINE_CSS", False) else None
        if css is None:
            parts.append(format_html('<link rel="stylesheet" href="{}">', static(name)))
        else:
            parts.append(format_html("<style>{}</style>", mark_safe(css)))
    return mark_safe("\n  ".join(parts))
