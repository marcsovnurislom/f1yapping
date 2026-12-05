"""Jolpica → database synchronisation.

`sync_season` is the only writer of F1 data. It is idempotent: every row is matched on Jolpica's
ids (and race/kind), written only when something actually changed, and a second run with the same
data reports zero created and zero updated rows.

Full mode (first load, or from a snapshot) reads whole-season endpoints. Incremental mode reads
only rounds that have started but have no results yet, plus rounds from the last few days
(stewards' penalties arrive late).
"""

from __future__ import annotations

import logging
import traceback
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from django.db import models, transaction
from django.utils import timezone

from . import jolpica
from .models import (
    Circuit,
    Driver,
    OfficialConstructorStanding,
    OfficialDriverStanding,
    PointsSystem,
    QualifyingResult,
    Race,
    Result,
    Season,
    Session,
    SyncLog,
    Team,
)
from .team_colors import default_color, default_short_name

log = logging.getLogger(__name__)

RECHECK_WINDOW = timedelta(days=3)  # re-read finished rounds this long: penalties change results
SESSION_KEYS = {
    "FirstPractice": Session.Kind.FP1,
    "SecondPractice": Session.Kind.FP2,
    "ThirdPractice": Session.Kind.FP3,
    "SprintQualifying": Session.Kind.SPRINT_QUALIFYING,
    "SprintShootout": Session.Kind.SPRINT_QUALIFYING,  # 2023 name of the same session
    "Sprint": Session.Kind.SPRINT,
    "Qualifying": Session.Kind.QUALIFYING,
}


@dataclass
class Stats:
    created: Counter = field(default_factory=Counter)
    updated: Counter = field(default_factory=Counter)
    deleted: Counter = field(default_factory=Counter)

    def as_dict(self) -> dict:
        return {"created": dict(self.created), "updated": dict(self.updated), "deleted": dict(self.deleted)}

    @property
    def changed(self) -> int:
        return sum(self.created.values()) + sum(self.updated.values()) + sum(self.deleted.values())


def parse_moment(day: str, clock: str | None) -> tuple[datetime, bool]:
    """Jolpica date + optional time ("04:00:00Z") → aware UTC datetime, and whether the time was known."""
    d = date.fromisoformat(day)
    if not clock:
        return datetime(d.year, d.month, d.day, tzinfo=UTC), False
    t = datetime.strptime(clock.rstrip("Z")[:8], "%H:%M:%S").time()
    return datetime.combine(d, t, tzinfo=UTC), True


def _int(value) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


class Writer:
    """Upserts that touch the database only when a value differs."""

    def __init__(self, stats: Stats):
        self.stats = stats
        self.drivers: dict[str, Driver] = {}
        self.teams: dict[str, Team] = {}

    def upsert(self, model: type[models.Model], lookup: dict, values: dict) -> models.Model:
        name = model.__name__
        obj = model.objects.filter(**lookup).first()
        if obj is None:
            obj = model.objects.create(**lookup, **values)
            self.stats.created[name] += 1
            return obj
        changed = [k for k, v in values.items() if getattr(obj, k) != v]
        if changed:
            for k in changed:
                setattr(obj, k, values[k])
            obj.save(update_fields=changed)
            self.stats.updated[name] += 1
        return obj

    def driver(self, data: dict) -> Driver:
        api_id = data["driverId"]
        if api_id not in self.drivers:
            dob = data.get("dateOfBirth")
            self.drivers[api_id] = self.upsert(
                Driver,
                {"api_id": api_id},
                {
                    "code": data.get("code", ""),
                    "number": _int(data.get("permanentNumber")),
                    "given_name": data.get("givenName", ""),
                    "family_name": data.get("familyName", ""),
                    "date_of_birth": date.fromisoformat(dob) if dob else None,
                    "nationality": data.get("nationality", ""),
                    "url": data.get("url", ""),
                },
            )
        return self.drivers[api_id]

    def team(self, data: dict) -> Team:
        """Name and nationality follow the API; colour and short name belong to the admin."""
        api_id = data["constructorId"]
        if api_id not in self.teams:
            team = self.upsert(
                Team,
                {"api_id": api_id},
                {
                    "name": data.get("name", api_id),
                    "nationality": data.get("nationality", ""),
                    "url": data.get("url", ""),
                },
            )
            filled = []
            if team.color == Team._meta.get_field("color").default and (color := default_color(api_id)):
                team.color = color
                filled.append("color")
            if not team.short_name and (short := default_short_name(api_id)):
                team.short_name = short
                filled.append("short_name")
            if filled:
                team.save(update_fields=filled)
            self.teams[api_id] = team
        return self.teams[api_id]


# ---------- calendar ----------


def sync_calendar(fetcher, year: int, writer: Writer) -> dict[int, Race]:
    calendar = [race for page in jolpica.pages(fetcher, str(year)) for race in page["RaceTable"]["Races"]]
    season = writer.upsert(
        Season, {"year": year}, {"rounds": len(calendar), "points_system": PointsSystem.for_season(year)}
    )
    by_round: dict[int, Race] = {}
    for data in calendar:
        c = data["Circuit"]
        loc = c.get("Location", {})
        circuit = writer.upsert(
            Circuit,
            {"api_id": c["circuitId"]},
            {
                "name": c.get("circuitName", ""),
                "locality": loc.get("locality", ""),
                "country": loc.get("country", ""),
                "lat": float(loc["lat"]) if loc.get("lat") else None,
                "lng": float(loc["long"]) if loc.get("long") else None,
                "url": c.get("url", ""),
            },
        )
        start, known = parse_moment(data["date"], data.get("time"))
        race = writer.upsert(
            Race,
            {"season": season, "round": int(data["round"])},
            {
                "name": data["raceName"],
                "circuit": circuit,
                "race_start": start,
                "time_known": known,
                "url": data.get("url", ""),
            },
        )
        sessions = {Session.Kind.RACE: (start, known)}
        for key, kind in SESSION_KEYS.items():
            if key in data:
                sessions[kind] = parse_moment(data[key]["date"], data[key].get("time"))
        for kind, (moment, moment_known) in sessions.items():
            writer.upsert(
                Session, {"race": race, "kind": kind}, {"start": moment, "time_known": moment_known}
            )
        dropped = race.sessions.exclude(kind__in=list(sessions))
        if dropped.exists():
            writer.stats.deleted["Session"] += dropped.delete()[1].get("f1data.Session", 0)
        by_round[race.round] = race

    # A round that left the calendar (cancelled) goes too, unless it already has results.
    gone = Race.objects.filter(season=season).exclude(round__in=list(by_round)).filter(results__isnull=True)
    if gone.exists():
        writer.stats.deleted["Race"] += gone.delete()[1].get("f1data.Race", 0)
    return by_round


# ---------- results ----------


def apply_results(race: Race, kind: str, rows: list[dict], writer: Writer) -> None:
    keep = []
    for row in rows:
        driver = writer.driver(row["Driver"])
        writer.upsert(
            Result,
            {"race": race, "kind": kind, "driver": driver},
            {
                "team": writer.team(row["Constructor"]),
                "number": _int(row.get("number")),
                "grid": _int(row.get("grid")),
                "position": int(row["position"]),
                "position_text": row.get("positionText", row["position"]),
                "status": row.get("status", ""),
                "points": Decimal(row.get("points", "0")),
                "laps": _int(row.get("laps")) or 0,
                "time": row.get("Time", {}).get("time", ""),
                "millis": _int(row.get("Time", {}).get("millis")),
            },
        )
        keep.append(driver.pk)
    stale = Result.objects.filter(race=race, kind=kind).exclude(driver__in=keep)
    if stale.exists():
        writer.stats.deleted["Result"] += stale.delete()[0]


def apply_qualifying(race: Race, rows: list[dict], writer: Writer) -> None:
    keep = []
    for row in rows:
        driver = writer.driver(row["Driver"])
        writer.upsert(
            QualifyingResult,
            {"race": race, "driver": driver},
            {
                "team": writer.team(row["Constructor"]),
                "position": int(row["position"]),
                "q1": row.get("Q1", ""),
                "q2": row.get("Q2", ""),
                "q3": row.get("Q3", ""),
            },
        )
        keep.append(driver.pk)
    stale = QualifyingResult.objects.filter(race=race).exclude(driver__in=keep)
    if stale.exists():
        writer.stats.deleted["QualifyingResult"] += stale.delete()[0]


def apply_standings(race: Race, drivers: list[dict], teams: list[dict], writer: Writer) -> None:
    for row in drivers:
        constructors = row.get("Constructors") or []
        writer.upsert(
            OfficialDriverStanding,
            {"race": race, "driver": writer.driver(row["Driver"])},
            {
                "team": writer.team(constructors[-1]) if constructors else None,
                "position": _int(row.get("position")),
                "position_text": row.get("positionText", ""),
                "points": Decimal(row["points"]),
                "wins": _int(row.get("wins")) or 0,
            },
        )
    for row in teams:
        writer.upsert(
            OfficialConstructorStanding,
            {"race": race, "team": writer.team(row["Constructor"])},
            {
                "position": _int(row.get("position")),
                "position_text": row.get("positionText", ""),
                "points": Decimal(row["points"]),
                "wins": _int(row.get("wins")) or 0,
            },
        )


def rounds_to_refresh(races: dict[int, Race], now: datetime) -> tuple[list[int], list[int]]:
    """Incremental plan → (rounds whose race/sprint results to read, rounds needing only qualifying)."""
    with_results = set(
        Result.objects.filter(race__in=races.values(), kind=Result.Kind.RACE).values_list(
            "race__round", flat=True
        )
    )
    results, quali_only = [], []
    for number, race in sorted(races.items()):
        if race.race_start <= now:
            if number not in with_results or race.race_start >= now - RECHECK_WINDOW:
                results.append(number)
        elif race.sessions.filter(kind=Session.Kind.QUALIFYING, start__lte=now).exists():
            quali_only.append(number)
    return results, quali_only


def sync_season(year: int, fetcher, *, full: bool = False, now: datetime | None = None) -> SyncLog:
    """Bring one season up to date. Returns the SyncLog row of this run."""
    now = now or timezone.now()
    mode = "full" if full else "incremental"
    entry = SyncLog.objects.create(season=year, source=fetcher.source, mode=mode)
    stats = Stats()
    writer = Writer(stats)
    errors: list[str] = []
    touched: set[int] = set()
    try:
        with transaction.atomic():
            races = sync_calendar(fetcher, year, writer)

        sprint_rounds = {n for n, r in races.items() if r.sessions.filter(kind=Session.Kind.SPRINT).exists()}
        if full:
            by_kind = {
                "results": {int(r["round"]): r for r in jolpica.races(fetcher, f"{year}/results", "Results")},
                "sprint": {
                    int(r["round"]): r for r in jolpica.races(fetcher, f"{year}/sprint", "SprintResults")
                },
                "qualifying": {
                    int(r["round"]): r
                    for r in jolpica.races(fetcher, f"{year}/qualifying", "QualifyingResults")
                },
            }
            result_rounds = sorted(by_kind["results"])
            quali_rounds = sorted(by_kind["qualifying"])
        else:
            result_rounds, quali_only = rounds_to_refresh(races, now)
            quali_rounds = result_rounds + quali_only
            by_kind = defaultdict(dict)

        for number in sorted(set(result_rounds) | set(quali_rounds)):
            race = races.get(number)
            if race is None:
                errors.append(f"round {number}: results without a calendar entry")
                continue
            try:
                with transaction.atomic():
                    _sync_round(
                        fetcher, year, race, number, full, by_kind, sprint_rounds, result_rounds, writer
                    )
                touched.add(number)
            except jolpica.BudgetExceeded:
                raise
            except Exception as exc:  # one bad round must not stop the others
                log.exception("sync of %s round %s failed", year, number)
                errors.append(f"round {number}: {exc}")
    except Exception as exc:
        errors.append(f"{type(exc).__name__}: {exc}\n{traceback.format_exc(limit=3)}")
        entry.status = SyncLog.Status.FAILED if not touched else SyncLog.Status.PARTIAL
    else:
        entry.status = SyncLog.Status.PARTIAL if errors else SyncLog.Status.OK
    entry.finished_at = timezone.now()
    entry.requests = fetcher.requests
    entry.rounds = sorted(touched)
    entry.stats = stats.as_dict()
    entry.errors = "\n".join(errors)
    entry.save()
    if touched:
        from .signals import season_synced

        # listeners (predictions scoring) must never break a sync
        for _receiver, response in season_synced.send_robust(
            sender=SyncLog, year=year, rounds=sorted(touched)
        ):
            if isinstance(response, Exception):
                log.error("after-sync listener failed: %s", response)
    return entry


def _sync_round(fetcher, year, race, number, full, by_kind, sprint_rounds, result_rounds, writer) -> None:
    if full:
        race_rows = by_kind["results"].get(number, {}).get("Results", [])
        sprint_rows = by_kind["sprint"].get(number, {}).get("SprintResults", [])
        quali_rows = by_kind["qualifying"].get(number, {}).get("QualifyingResults", [])
    else:
        quali_rows = _round_rows(fetcher, f"{year}/{number}/qualifying", "QualifyingResults")
        race_rows = sprint_rows = []
        if number in result_rounds:
            race_rows = _round_rows(fetcher, f"{year}/{number}/results", "Results")
            if number in sprint_rounds:
                sprint_rows = _round_rows(fetcher, f"{year}/{number}/sprint", "SprintResults")

    if quali_rows:
        apply_qualifying(race, quali_rows, writer)
    if sprint_rows:
        apply_results(race, Result.Kind.SPRINT, sprint_rows, writer)
    if race_rows:
        apply_results(race, Result.Kind.RACE, race_rows, writer)
        drivers_round, drivers = jolpica.standings(
            fetcher, f"{year}/{number}/driverStandings", "DriverStandings"
        )
        teams_round, teams = jolpica.standings(
            fetcher, f"{year}/{number}/constructorStandings", "ConstructorStandings"
        )
        if drivers_round == number and teams_round == number:
            apply_standings(race, drivers, teams, writer)


def _round_rows(fetcher, path: str, list_key: str) -> list[dict]:
    found = jolpica.races(fetcher, path, list_key)
    return found[0][list_key] if found else []


def dump_snapshot(year: int, fetcher) -> int:
    """Read every endpoint a full sync of `year` needs; the fetcher records the raw pages to disk."""
    calendar = [r for page in jolpica.pages(fetcher, str(year)) for r in page["RaceTable"]["Races"]]
    jolpica.races(fetcher, f"{year}/sprint", "SprintResults")
    jolpica.races(fetcher, f"{year}/qualifying", "QualifyingResults")
    finished = [int(r["round"]) for r in jolpica.races(fetcher, f"{year}/results", "Results")]
    for number in finished:
        jolpica.standings(fetcher, f"{year}/{number}/driverStandings", "DriverStandings")
        jolpica.standings(fetcher, f"{year}/{number}/constructorStandings", "ConstructorStandings")
    return len(calendar)


def latest_sync() -> SyncLog | None:
    return SyncLog.objects.exclude(status=SyncLog.Status.RUNNING).order_by("-pk").first()


def next_sync_delay(now: datetime | None = None) -> timedelta:
    """Every 15 minutes during a race weekend (FP1 → race + 6 h), otherwise every 6 hours."""
    now = now or timezone.now()
    weekend = Race.objects.filter(
        race_start__gte=now - timedelta(hours=6),
        sessions__start__lte=now + timedelta(minutes=15),
    ).exists()
    return timedelta(minutes=15) if weekend else timedelta(hours=6)
