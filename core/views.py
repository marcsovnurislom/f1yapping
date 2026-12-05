from django.conf import settings
from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import render
from django.utils.translation import gettext_lazy as _

from f1data.selectors import current_season, lanes
from f1data.standings import f1_standings, f15_standings

from .concepts import CONCEPTS, NAV_VARIANTS, PHOTO_CREDITS, concept_context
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
    """Front page, all real: the newest story on top, the next six in the clippings grid, readers'
    comments as intercepted radio, popular this week, and the four standings."""
    from news import selectors as news

    sample = concept_context()
    stories = news.latest(8)
    hero, grid = (stories[0], stories[1:7]) if stories else (None, [])
    comments = news.latest_comments(6)
    context = {
        "hero": hero,
        "grid": grid,
        "ticker": stories[:8] if len(stories) > 1 else [],
        "radio": comments,
        "radio_data": [[f"{c.author.username} · {c.article.title[:60]}", c.text[:160]] for c in comments],
        "popular": news.popular_week(5),
        "sponsors": sample["sponsors"],
        "halftone_medical": sample["halftone_medical"],
        "photo_credits": PHOTO_CREDITS,
        "links": {
            "news": link("news:list", "news"),
            "f1": link("standings:f1", "f1"),
            "f15": link("standings:f15", "f15"),
            "predict": link("predictions:index", "predict"),
        },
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
            leader_points=f1.leader_points,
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


def robots_txt(request: HttpRequest) -> HttpResponse:
    """Everything public is open; accounts, the editor, forms and drafts are not for crawlers."""
    from .seo import absolute

    closed = [
        "/admin/",
        "/*/admin/",
        "/*/accounts/",
        "/*/news/write/",
        "/*/news/mine/",
        "/*/news/images/",
        "/*/news/comments/",
        "/*/news/search/",
        "/*/predict/submit/",
        "/*/soon/",
        "/*/styleguide/",
        "/i18n/",
    ]
    lines = [
        "User-agent: *",
        *[f"Disallow: {path}" for path in closed],
        "",
        f"Sitemap: {absolute(request, '/sitemap.xml')}",
    ]
    return HttpResponse("\n".join(lines) + "\n", content_type="text/plain; charset=utf-8")
