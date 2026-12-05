"""Championship tables (F1 and F1.5) and the driver and team pages."""

from django.core.cache import cache
from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.utils.translation import get_language, gettext
from django.utils.translation import gettext_lazy as _

from core.navigation import link
from f1data import lab as f1x
from f1data.models import Driver, Season, Team
from f1data.selectors import current_season, driver_season, season_rounds, team_season, tower_rows
from f1data.services import latest_sync
from f1data.standings import Standings, f1_standings, f15_standings, standings_for

from . import og

VIEWS = (("drivers", _("Пилоты")), ("constructors", _("Конструкторы")), ("dynamics", _("Динамика")))


def _view(request: HttpRequest) -> str:
    view = request.GET.get("view", "drivers")
    return view if view in dict(VIEWS) else "drivers"


def _board(context: dict, standings: Standings, year: int, view: str) -> None:
    """What the switchable board shows: a timing tower, or the dynamics chart."""
    if view == "dynamics":
        context["chart"] = f1x.dynamics(standings, year) if standings.rounds else None
    else:
        context["rows"] = tower_rows(
            standings.teams if view == "constructors" else standings.drivers, teams=view == "constructors"
        )


def _tables(year: int) -> tuple[Standings, Standings]:
    return f1_standings(year), f15_standings(year)


def table(request: HttpRequest, kind: str) -> HttpResponse:
    view = _view(request)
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
        _board(context, standings, year, view)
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


# ---------- Лаборатория F1.X ----------


def _lab_world(year: int, raw: str | None) -> dict:
    """Everything about one F1.X world that both the page and its share picture need."""
    f1 = f1_standings(year)
    order = [t.id for t in f1.teams]  # the official Constructors' order
    excluded = f1x.parse_exclude(raw, order)
    standings = standings_for(year, excluded) if excluded else f1
    teams = {t.api_id: t for t in Team.objects.filter(api_id__in=order)}
    names = [teams[t].display_name if t in teams else t for t in excluded]
    season = Season.objects.filter(year=year).first()
    complete = bool(season and season.rounds and len(f1.rounds) >= season.rounds)
    return {
        "f1": f1,
        "order": order,
        "teams": teams,
        "excluded": excluded,
        "standings": standings,
        "names": names,
        "headline": f1x.headline(standings, names, len(order), complete=complete),
    }


def lab(request: HttpRequest) -> HttpResponse:
    view = _view(request)
    year = current_season()
    context = {"season": year, "view": view, "switch": VIEWS, "kind": "lab", "compare": True}
    if not year:
        return render(request, "standings/lab.html", context)
    world = _lab_world(year, request.GET.get("exclude"))
    excluded, standings, f1 = world["excluded"], world["standings"], world["f1"]
    param = f1x.as_param(excluded)
    keep = f"exclude={param}&" if param else ""
    view_q = "" if view == "drivers" else f"view={view}"

    def url(chosen) -> str:
        parts = [p for p in (f"exclude={f1x.as_param(chosen)}" if chosen else "", view_q) if p]
        return "?" + "&".join(parts) if parts else "?"

    chips = []
    for team_id in world["order"]:
        team = world["teams"].get(team_id)
        out = team_id in excluded
        toggled = [t for t in world["order"] if (t in excluded) != (t == team_id)]
        chips.append(
            {
                "id": team_id,
                "name": team.display_name if team else team_id,
                "color": team.color if team else "#888888",
                "ink": f1x.ink_on(team.color if team else "#888888"),
                "out": out,
                "url": url(toggled),
            }
        )
    found = f1x.presets(year)
    _board(context, standings, year, view)
    if view == "constructors":
        was = {e.id: e.position for e in f1.teams}
    else:
        was = {e.id: e.position for e in f1.drivers}
    for row in context.get("rows", []):
        row["f1_pos"] = was.get(row["id"])
        row["change"] = (row["f1_pos"] - row["pos"]) if row["f1_pos"] else None
    leader = standings.drivers[0] if standings.drivers else None
    og_query = f"?exclude={param}" if param else ""
    context.update(
        excluded_ids=excluded,
        chips=chips,
        presets=[
            {"label": p.label, "url": url(list(p.excluded)), "on": p.key == f1x.preset_for(excluded, found)}
            for p in found
        ],
        headline=world["headline"],
        without=world["names"],
        keep=keep,
        leader=tower_rows([leader])[0] if leader else None,
        leader_f1_pos={e.id: e.position for e in f1.drivers}.get(leader.id) if leader else None,
        rounds_done=len(standings.rounds),
        share_url=request.build_absolute_uri(reverse("standings:lab") + og_query),
        og_image=request.build_absolute_uri(reverse("standings:lab_og") + og_query),
        all_out=bool(world["order"]) and len(excluded) == len(world["order"]),
    )
    if request.htmx and request.htmx.target == "standings":
        return render(request, "standings/_board.html", context)
    template = "standings/_lab.html" if request.htmx else "standings/lab.html"
    return render(request, template, context)


def lab_og(request: HttpRequest) -> HttpResponse:
    """The share picture for a Лаборатория link, cached until the next sync."""
    year = current_season()
    if not year:
        raise Http404
    world = _lab_world(year, request.GET.get("exclude"))
    sync = latest_sync()
    key = f"lab-og:{get_language()}:{f1x.as_param(world['excluded']) or '-'}:{sync.pk if sync else 0}"
    png = cache.get(key)
    if png is None:
        without = (gettext("Без: %(teams)s") % {"teams": ", ".join(world["names"])}) if world["names"] else ""
        png = og.render(world["headline"], without, gettext("Лаборатория F1.X"))
        cache.set(key, png, 60 * 60 * 24)
    response = HttpResponse(png, content_type="image/png")
    response["Cache-Control"] = "public, max-age=86400"
    return response
