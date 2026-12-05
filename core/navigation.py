"""Main navigation. A section whose URL does not exist yet (a later stage) links to its
"soon" page, so the header is complete from day one and each section switches to its
real page by itself as soon as the stage that builds it adds the url."""

from dataclasses import dataclass

from django.urls import NoReverseMatch, reverse
from django.utils.functional import Promise
from django.utils.translation import gettext_lazy as _


@dataclass(frozen=True)
class NavItem:
    label: str | Promise
    url_name: str
    slug: str  # the "soon" page of a section that is not built yet: /soon/<slug>/
    f15: bool = False  # F1.5 items wear the safety-car yellow


MAIN_NAV: tuple[NavItem, ...] = (
    NavItem(_("Главная"), "core:home", "home"),
    NavItem(_("Новости"), "news:list", "news"),
    NavItem(_("Таблица F1"), "standings:f1", "f1"),
    NavItem(_("Таблица F1.5"), "standings:f15", "f15", f15=True),
    NavItem(_("Расписание"), "schedule:index", "schedule"),
    NavItem(_("Лаборатория F1.X"), "standings:lab", "lab"),
    NavItem(_("Прогнозы"), "predictions:index", "predict"),
)


def safe_reverse(url_name: str) -> str | None:
    try:
        return reverse(url_name)
    except NoReverseMatch:
        return None


def soon_url(slug: str) -> str:
    return reverse("core:soon", args=[slug])


def link(url_name: str, slug: str) -> str:
    """The real page if it exists, otherwise the section's "soon" page."""
    return safe_reverse(url_name) or soon_url(slug)


def build_nav(current_view: str | None, current_section: str | None = None) -> list[dict]:
    items = []
    for item in MAIN_NAV:
        url = safe_reverse(item.url_name)
        namespace = item.url_name.split(":")[0]
        if current_view == "core:soon":
            active = current_section == item.slug
        elif item.url_name == "core:home":
            active = current_view == "core:home"
        else:
            active = bool(current_view) and (
                current_view == item.url_name
                or (namespace not in {"core", "standings"} and current_view.startswith(namespace + ":"))
            )
        items.append(
            {
                "label": item.label,
                "url": url or soon_url(item.slug),
                "soon": url is None,
                "active": active,
                "f15": item.f15,
                "slug": item.slug,
            }
        )
    return items
