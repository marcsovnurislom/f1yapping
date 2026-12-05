"""Read-side helpers for templates: small, query-light, no API calls."""

from __future__ import annotations

from datetime import datetime, timedelta

from django.utils import timezone

from .models import Race, Session

SESSION_LENGTH = {Session.Kind.RACE: timedelta(hours=2)}  # anything else: one hour
RACE_HANGOVER = timedelta(hours=3)  # the weekend stays "current" this long after the race starts


def next_event(now: datetime | None = None) -> dict:
    """The race weekend for the strip under the nav.

    {"state": "upcoming" | "live", "round", "name", "session", "session_start", "race_start"}
    or {"state": "offseason"} when the calendar has nothing ahead.
    """
    now = now or timezone.now()
    race = (
        Race.objects.filter(race_start__gte=now - RACE_HANGOVER)
        .select_related("circuit")
        .order_by("race_start")
        .first()
    )
    if race is None:
        return {"state": "offseason"}
    sessions = list(race.sessions.all())
    event = {"round": race.round, "name": race.name, "race_start": race.race_start, "season": race.season_id}
    for s in sessions:
        if s.start <= now < s.start + SESSION_LENGTH.get(s.kind, timedelta(hours=1)):
            return {**event, "state": "live", "session": s.get_kind_display(), "session_start": s.start}
    upcoming = [s for s in sessions if s.start > now]
    if not upcoming:  # the race finished a moment ago; the next weekend is not here yet
        return {
            **event,
            "state": "finished",
            "session": Session.Kind.RACE.label,
            "session_start": race.race_start,
        }
    first = min(upcoming, key=lambda s: s.start)
    return {**event, "state": "upcoming", "session": first.get_kind_display(), "session_start": first.start}


def current_season() -> int | None:
    """The latest season that has results (the one the site's tables show)."""
    from .models import Result

    return Result.objects.order_by("-race__season_id").values_list("race__season_id", flat=True).first()


def tower_rows(entries, limit: int | None = None, *, teams: bool = False) -> list[dict]:
    """A computed table shaped for templates: names, colours, links, gaps, movement."""
    from django.urls import reverse

    from .models import Driver, Team

    top = list(entries[:limit] if limit else entries)
    team_ids = {e.id if teams else e.team for e in top}
    team_by_id = {t.api_id: t for t in Team.objects.filter(api_id__in=team_ids)}
    drivers = {} if teams else {d.api_id: d for d in Driver.objects.filter(api_id__in=[e.id for e in top])}
    leader = top[0].points if top else 0
    rows = []
    for e in top:
        team = team_by_id.get(e.id if teams else e.team)
        driver = None if teams else drivers[e.id]
        rows.append(
            {
                "id": e.id,
                "pos": e.position,
                "name": team.display_name if teams else driver.family_name,
                "full_name": team.name if teams else driver.full_name,
                "code": "" if teams else driver.code,
                "number": None if teams else driver.number,
                "team": team.display_name if team else "",
                "team_color": team.color if team else "#888888",
                "points": _num(e.points),
                "gap": _num(leader - e.points),
                "wins": e.wins,
                "podiums": e.podiums,
                "change": e.change,
                "url": reverse("standings:team" if teams else "standings:driver", args=[e.id]),
                "team_url": reverse("standings:team", args=[team.api_id]) if team and not teams else "",
            }
        )
    return rows


def lanes(entries, limit: int = 4, *, teams: bool = False) -> list[dict]:
    """Top of a computed table, for the drag-race lanes on the front page."""
    return tower_rows(entries, limit, teams=teams)


def _num(value):
    return int(value) if value == int(value) else float(value)


# ---------- schedule ----------


def weekend_start(race: Race) -> datetime:
    starts = [s.start for s in race.sessions.all()]
    return min(starts) if starts else race.race_start


def calendar(year: int, now: datetime | None = None) -> list[dict]:
    """Every round of a season with its sessions, marked past / current / upcoming."""
    from .models import Result

    now = now or timezone.now()
    races = list(
        Race.objects.filter(season_id=year)
        .select_related("circuit")
        .prefetch_related("sessions")
        .order_by("round")
    )
    finished = set(
        Result.objects.filter(race__season_id=year, kind=Result.Kind.RACE).values_list(
            "race__round", flat=True
        )
    )
    current = next((r for r in races if r.race_start >= now - RACE_HANGOVER), None)
    rounds = []
    for race in races:
        if race is current:
            state = "current"
        elif race.round in finished or race.race_start < now:
            state = "past"
        else:
            state = "upcoming"
        rounds.append(
            {
                "race": race,
                "state": state,
                "start": weekend_start(race),
                "sessions": sorted(race.sessions.all(), key=lambda s: s.start),
                "has_results": race.round in finished,
            }
        )
    return rounds


def podiums(year: int, excluded: frozenset[str] | set[str]) -> dict[int, dict]:
    """Per finished round: the top three of the race, and the race winner of F1.5."""
    from .models import Result

    found: dict[int, dict] = {}
    rows = (
        Result.objects.filter(race__season_id=year, kind=Result.Kind.RACE)
        .select_related("driver", "team", "race")
        .order_by("race__round", "position")
    )
    for r in rows:
        entry = found.setdefault(r.race.round, {"top3": [], "f15": None})
        if r.position <= 3:
            entry["top3"].append(r)
        if entry["f15"] is None and r.team.api_id not in excluded and r.classified:
            entry["f15"] = r
    return found


def round_results(race: Race, excluded: frozenset[str] | set[str]) -> dict:
    """Race, sprint and qualifying of one round. Race and sprint rows carry their F1.5 place."""
    from .models import QualifyingResult, Result

    def with_f15(kind):
        rows = list(
            Result.objects.filter(race=race, kind=kind).select_related("driver", "team").order_by("position")
        )
        place = 0
        for r in rows:
            if r.team.api_id in excluded:
                r.f15_place = None
            else:
                place += 1
                r.f15_place = place
        return rows

    return {
        "race": with_f15(Result.Kind.RACE),
        "sprint": with_f15(Result.Kind.SPRINT),
        "qualifying": list(
            QualifyingResult.objects.filter(race=race).select_related("driver", "team").order_by("position")
        ),
    }


# ---------- drivers and teams ----------


def season_rounds(year: int) -> dict[int, Race]:
    return {r.round: r for r in Race.objects.filter(season_id=year).select_related("circuit")}


def driver_season(driver, year: int) -> list[dict]:
    """One line per round the driver entered: race (the round), quali, sprint, gp (race result), points."""
    from .models import QualifyingResult, Result

    lines: dict[int, dict] = {}
    for r in Result.objects.filter(race__season_id=year, driver=driver).select_related("race", "team"):
        line = lines.setdefault(r.race.round, {"race": r.race, "team": r.team, "points": 0})
        line["gp" if r.kind == Result.Kind.RACE else "sprint"] = r
        line["points"] += r.points
        if r.kind == Result.Kind.RACE:
            line["team"] = r.team
    for q in QualifyingResult.objects.filter(race__season_id=year, driver=driver).select_related("race"):
        if q.race.round in lines:
            lines[q.race.round]["quali"] = q
    return [lines[n] for n in sorted(lines)]


def team_season(team, year: int) -> list[dict]:
    """One line per round: each car's race result and the team's points (race + sprint)."""
    from .models import Result

    lines: dict[int, dict] = {}
    rows = (
        Result.objects.filter(race__season_id=year, team=team)
        .select_related("race", "driver")
        .order_by("race__round", "kind", "position")
    )
    for r in rows:
        line = lines.setdefault(r.race.round, {"race": r.race, "cars": [], "points": 0})
        line["points"] += r.points
        if r.kind == Result.Kind.RACE:
            line["cars"].append(r)
    return [lines[n] for n in sorted(lines)]
