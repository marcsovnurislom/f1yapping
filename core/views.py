from django.conf import settings
from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import render

from .concepts import CONCEPTS, NAV_VARIANTS, concept_context
from .forms import StyleguideDemoForm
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


def home(request: HttpRequest) -> HttpResponse:
    # News grid and mini-tables arrive in stage 6.
    return render(request, "core/home.html")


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
