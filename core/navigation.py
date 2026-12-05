"""Main navigation. Items whose URL does not exist yet (later stages) render as
disabled "soon" items, so the header is complete from day one and lights up
by itself as each stage adds its urls."""

from dataclasses import dataclass

from django.urls import NoReverseMatch, reverse
from django.utils.functional import Promise
from django.utils.translation import gettext_lazy as _


@dataclass(frozen=True)
class NavItem:
    label: str | Promise
    url_name: str
    f15: bool = False  # F1.5 items wear the safety-car yellow


MAIN_NAV: tuple[NavItem, ...] = (
    NavItem(_("Главная"), "core:home"),
    NavItem(_("Новости"), "news:list"),
    NavItem(_("Таблица F1"), "standings:f1"),
    NavItem(_("Таблица F1.5"), "standings:f15", f15=True),
    NavItem(_("Расписание"), "schedule:index"),
    NavItem(_("Лаборатория F1.X"), "standings:lab"),
    NavItem(_("Прогнозы"), "predictions:index"),
)


def safe_reverse(url_name: str) -> str | None:
    try:
        return reverse(url_name)
    except NoReverseMatch:
        return None


def build_nav(current_view: str | None) -> list[dict]:
    items = []
    for item in MAIN_NAV:
        url = safe_reverse(item.url_name)
        namespace = item.url_name.split(":")[0]
        if item.url_name == "core:home":
            active = current_view == "core:home"
        else:
            active = bool(current_view) and (
                current_view == item.url_name
                or (namespace not in {"core", "standings"} and current_view.startswith(namespace + ":"))
            )
        items.append({"label": item.label, "url": url, "active": active, "f15": item.f15})
    return items
