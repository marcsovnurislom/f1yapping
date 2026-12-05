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


def lanes(entries, limit: int = 4, *, teams: bool = False) -> list[dict]:
    """Top of a computed table, shaped for the drag-race lanes on the front page."""
    from .models import Driver, Team

    top = entries[:limit]
    team_ids = {e.id if teams else e.team for e in top}
    team_by_id = {t.api_id: t for t in Team.objects.filter(api_id__in=team_ids)}
    drivers = {} if teams else {d.api_id: d for d in Driver.objects.filter(api_id__in=[e.id for e in top])}
    rows = []
    for e in top:
        team = team_by_id.get(e.id if teams else e.team)
        rows.append(
            {
                "pos": e.position,
                "name": team.display_name if teams else drivers[e.id].family_name,
                "team": team.display_name if team else "",
                "team_color": team.color if team else "#888888",
                "points": int(e.points) if e.points == int(e.points) else float(e.points),
            }
        )
    return rows
