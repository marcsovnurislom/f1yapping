"""Small UI helpers shared by every component template."""

from django import template
from django.utils.html import format_html
from django.utils.safestring import mark_safe

register = template.Library()

# Hand-drawn 24x24 stroke icons. Kept deliberately few: icons support text, never decorate.
_ICONS = {
    "arrow-right": '<path d="M4 12h15M13 6l6 6-6 6"/>',
    "arrow-left": '<path d="M20 12H5M11 6l-6 6 6 6"/>',
    "menu": '<path d="M3 7h18M3 12h12M3 17h18"/>',
    "close": '<path d="M5 5l14 14M19 5L5 19"/>',
    "user": '<circle cx="12" cy="8" r="4"/><path d="M4 21c1.5-4 4.5-6 8-6s6.5 2 8 6"/>',
    "search": '<circle cx="11" cy="11" r="7"/><path d="M16.5 16.5L21 21"/>',
    "clock": '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
    "flag": '<path d="M5 21V4M5 4h11l-2 4 2 4H5"/>',
    "comment": '<path d="M4 5h16v11H9l-5 4z"/>',
    "image": '<rect x="3" y="5" width="18" height="14"/><path d="M3 16l5-5 4 4 3-3 6 6"/>',
}


@register.simple_tag
def icon(name: str, size: int = 18, label: str = "") -> str:
    """Inline SVG icon. With `label` it is announced to screen readers, otherwise hidden."""
    paths = _ICONS[name]
    a11y = format_html('role="img" aria-label="{}"', label) if label else mark_safe('aria-hidden="true"')
    return format_html(
        '<svg width="{0}" height="{0}" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
        'stroke-width="2" stroke-linecap="square" stroke-linejoin="miter" {1} focusable="false">{2}</svg>',
        size,
        a11y,
        mark_safe(paths),
    )


@register.inclusion_tag("components/delta.html")
def delta(value: int | None):
    """Position change since the previous round: +2 = gained two places."""
    if value is None:
        return {"kind": "none"}
    if value > 0:
        return {"kind": "up", "value": value}
    if value < 0:
        return {"kind": "down", "value": -value}
    return {"kind": "same", "value": 0}


@register.filter
def gap(points: int | float, leader_points: int | float) -> str:
    """Gap to the leader in timing-tower style: '—' for the leader, '+23' otherwise."""
    diff = (leader_points or 0) - (points or 0)
    if diff <= 0:
        return "—"
    return f"+{diff:g}"


@register.filter
def ld_json(value) -> str:
    """A <script type="application/ld+json"> block; <, > and & are escaped so it cannot end the tag."""
    import json

    from django.utils.safestring import mark_safe

    text = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    text = text.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    return mark_safe(f'<script type="application/ld+json">{text}</script>')
