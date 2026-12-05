"""Championship tables (F1 and F1.5) and the driver and team pages."""

from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, render
from django.utils.translation import gettext_lazy as _

from core.navigation import link
from f1data.models import Driver, Team
from f1data.selectors import current_season, driver_season, season_rounds, team_season, tower_rows
from f1data.standings import Standings, f1_standings, f15_standings

VIEWS = (("drivers", _("Пилоты")), ("constructors", _("Конструкторы")))


def _tables(year: int) -> tuple[Standings, Standings]:
    return f1_standings(year), f15_standings(year)


def table(request: HttpRequest, kind: str) -> HttpResponse:
    view = request.GET.get("view", "drivers")
    if view not in dict(VIEWS):
        view = "drivers"
    year = current_season()
    context = {
        "kind": kind,
        "view": view,
        "season": year,
        "switch": VIEWS,
        "lab_url": link("standings:lab", "lab"),
    }
    if year:
        standings = f1_standings(year) if kind == "f1" else f15_standings(year)
        context["rows"] = tower_rows(
            standings.teams if view == "constructors" else standings.drivers, teams=view == "constructors"
        )
        context["excluded"] = Team.objects.filter(api_id__in=standings.excluded).order_by("name")
        context["rounds_done"] = len(standings.rounds)
    template = "standings/_board.html" if request.htmx else "standings/table.html"
    return render(request, template, context)


def _entry(entries, api_id):
    return next((e for e in entries if e.id == api_id), None)


def _chart(entry, rounds: dict, order: list[int]) -> list[dict]:
    """Points scored per round, for the bar strip on driver and team pages."""
    if entry is None:
        return []
    top = max((p or 0 for p in entry.round_points), default=0) or 1
    return [
        {
            "round": n,
            "name": rounds[n].name if n in rounds else "",
            "points": p,
            "height": round(100 * (p or 0) / top),
            "position": pos,
        }
        for n, p, pos in zip(order, entry.round_points, entry.history_positions, strict=True)
    ]


def photo_credits(articles) -> str:
    from news.selectors import photo_credits as credits

    return credits(articles)


def tagged_news(**tag) -> list:
    """The latest public articles with this driver or team tag."""
    from news.models import Article
    from news.selectors import cards

    return list(cards(Article.objects.public().filter(**tag))[:6])


def driver(request: HttpRequest, api_id: str) -> HttpResponse:
    person = get_object_or_404(Driver, api_id=api_id)
    year = current_season()
    if not year:
        raise Http404
    f1, f15 = _tables(year)
    entry = _entry(f1.drivers, api_id)
    if entry is None:
        raise Http404
    team = Team.objects.filter(api_id=entry.team).first()
    return render(
        request,
        "standings/driver.html",
        {
            "driver": person,
            "team": team,
            "season": year,
            "f1": entry,
            "f15": _entry(f15.drivers, api_id),
            "f15_excluded": team is not None and team.api_id in f15.excluded,
            "f1_leader": f1.leader_points,
            "chart": _chart(entry, season_rounds(year), f1.rounds),
            "lines": driver_season(person, year),
            "news": (news := tagged_news(drivers=person)),
            "photo_credits": photo_credits(news),
        },
    )


def team(request: HttpRequest, api_id: str) -> HttpResponse:
    outfit = get_object_or_404(Team, api_id=api_id)
    year = current_season()
    if not year:
        raise Http404
    f1, f15 = _tables(year)
    entry = _entry(f1.teams, api_id)
    if entry is None:
        raise Http404
    drivers = [row for row in tower_rows(f1.drivers) if row["team"] == outfit.display_name]
    return render(
        request,
        "standings/team.html",
        {
            "team": outfit,
            "season": year,
            "f1": entry,
            "f15": _entry(f15.teams, api_id),
            "f15_excluded": api_id in f15.excluded,
            "drivers": drivers,
            "chart": _chart(entry, season_rounds(year), f1.rounds),
            "lines": team_season(outfit, year),
            "news": (news := tagged_news(teams=outfit)),
            "photo_credits": photo_credits(news),
        },
    )
