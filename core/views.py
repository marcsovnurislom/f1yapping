from django.conf import settings
from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import render
from django.utils.translation import gettext_lazy as _

from f1data.selectors import current_season, lanes
from f1data.standings import f1_standings, f15_standings

from .concepts import CONCEPTS, NAV_VARIANTS, concept_context
from .forms import StyleguideDemoForm
from .navigation import link
from .styleguide import sample_context

STYLEGUIDE_TOC = [
    ("palette", "Палитра"),
    ("type", "Типографика"),
    ("buttons", "Кнопки"),
    ("forms", "Формы"),
    ("marks", "Плашки и штампы"),
    ("tables", "Таблицы"),
    ("news", "Новости"),
    ("strips", "Полосы"),
    ("article", "Статья"),
    ("patterns", "Узоры"),
    ("states", "Состояния"),
]


SOON_SECTIONS = {
    "home": _("Главная"),
    "news": _("Новости"),
    "f1": _("Таблица F1"),
    "f15": _("Таблица F1.5"),
    "schedule": _("Расписание"),
    "lab": _("Лаборатория F1.X"),
    "predict": _("Прогнозы"),
    "search": _("Поиск"),
    "login": _("Вход"),
}


def home(request: HttpRequest) -> HttpResponse:
    """Front page. The standings are real (f1data); the stories are samples until the news stage."""
    context = {
        key: value for key, value in concept_context().items() if key not in {"concepts", "event_upcoming"}
    }
    context["links"] = {
        "news": link("news:list", "news"),
        "f1": link("standings:f1", "f1"),
        "f15": link("standings:f15", "f15"),
    }
    year = current_season()
    if year:
        f1, f15 = f1_standings(year), f15_standings(year)
        context.update(
            season=year,
            drivers_top4=lanes(f1.drivers),
            teams_top4=lanes(f1.teams, teams=True),
            drivers_f15=lanes(f15.drivers),
            teams_f15=lanes(f15.teams, teams=True),
            f15_without=lanes(f1.teams, len(f15.excluded), teams=True) if f15.excluded else [],
        )
    return render(request, "core/home.html", context)


def soon(request: HttpRequest, section: str) -> HttpResponse:
    """A section that a later stage builds. The nav links here until the real page exists."""
    if section not in SOON_SECTIONS:
        raise Http404
    return render(request, "core/soon.html", {"section": SOON_SECTIONS[section]})


def styleguide(request: HttpRequest) -> HttpResponse:
    """Living design system. Development only: in production the page does not exist."""
    if not settings.DEBUG:
        raise Http404
    form = StyleguideDemoForm()
    form_with_errors = StyleguideDemoForm(data={"title": "", "lang": "ru", "password": "1"})
    form_with_errors.is_valid()
    return render(
        request,
        "core/styleguide.html",
        {**sample_context(), "form": form, "form_with_errors": form_with_errors, "toc": STYLEGUIDE_TOC},
    )


def styleguide_devices(request: HttpRequest) -> HttpResponse:
    """Any page of the site inside phone and tablet frames (?path=/ru/...). Development only."""
    if not settings.DEBUG:
        raise Http404
    path = request.GET.get("path", "")
    if not path.startswith("/") or path.startswith("//"):
        path = request.path.removesuffix("devices/")
    width = request.GET.get("w", "")
    desktop = int(width) if width.isdigit() and 800 <= int(width) <= 1920 else None
    return render(request, "core/styleguide_devices.html", {"frame_path": path, "desktop_width": desktop})


def concept(request: HttpRequest, name: str) -> HttpResponse:
    """Three competing homepage designs on the same sample content. Development only."""
    if not settings.DEBUG or name not in CONCEPTS:
        raise Http404
    nav = request.GET.get("nav", "a")
    if nav not in NAV_VARIANTS:
        nav = "a"
    context = {**concept_context(), "current": name, "nav": nav, "nav_variants": NAV_VARIANTS}
    return render(request, f"core/concepts/{name}.html", context)
