"""Championship tables: official F1, F1.5 (without the top-4 teams) and any F1.X.

`compute_standings` is a pure function: rows in, tables out, no database. Everything that reads
the database or the cache lives in the small wrappers at the bottom.

How a table is built:
1. Each race and each sprint is taken alone. Its rows are sorted by the official order, the
   cars of excluded teams are dropped, and the rest are numbered again 1..N.
2. Points come from the points system, and only for a classified place (numeric positionText).
3. A team scores with the result's own team, so a mid-season driver move counts correctly.
4. Order: points, then countback: more 1st places in Grand Prix, then more 2nd places, and so
   on; if still equal, the same countback over sprint places. A tie that survives all of that (in
   practice: drivers on zero points who never finished) keeps the official order when one is given.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from decimal import Decimal

from django.core.cache import cache

RACE, SPRINT = "race", "sprint"


@dataclass(frozen=True)
class Row:
    """One car in one race or sprint, reduced to what the tables need."""

    round: int
    kind: str  # RACE | SPRINT
    position: int  # the official order, retirements included
    position_text: str  # a number = classified; R, D, E, W, F, N = not
    driver: str  # driverId
    team: str  # constructorId of THIS result

    @property
    def classified(self) -> bool:
        return self.position_text.isdigit()


@dataclass(frozen=True)
class Points:
    race: Sequence[int | float | Decimal]
    sprint: Sequence[int | float | Decimal] = ()

    def for_place(self, kind: str, place: int) -> Decimal:
        table = self.sprint if kind == SPRINT else self.race
        return Decimal(str(table[place - 1])) if 1 <= place <= len(table) else Decimal(0)


@dataclass
class Entry:
    """A line of a table: a driver or a team."""

    id: str
    points: Decimal = Decimal(0)
    wins: int = 0  # Grand Prix wins in THIS championship
    podiums: int = 0
    places: dict[int, int] = field(default_factory=lambda: defaultdict(int))  # GP place → how many times
    sprint_places: dict[int, int] = field(default_factory=lambda: defaultdict(int))
    team: str = ""  # drivers: the team of their latest counted result
    position: int = 0
    # per round, in the order of `Standings.rounds`: place in the table and points so far
    history_positions: list[int | None] = field(default_factory=list)
    history_points: list[Decimal] = field(default_factory=list)
    # per round: points scored in that round (race + sprint), None if not entered
    round_points: list[Decimal | None] = field(default_factory=list)

    @property
    def change(self) -> int | None:
        """Places gained (+) or lost (−) in the last round; None if absent before it."""
        if len(self.history_positions) < 2 or self.history_positions[-2] is None:
            return None
        return self.history_positions[-2] - self.position


@dataclass
class Standings:
    drivers: list[Entry]
    teams: list[Entry]
    rounds: list[int]
    excluded: frozenset[str]

    @property
    def leader_points(self) -> Decimal:
        return self.drivers[0].points if self.drivers else Decimal(0)


def countback_key(entry: Entry, depth: int) -> tuple:
    """Sort key: points ↓, then 1st places ↓, 2nd places ↓ … (shared by drivers and teams)."""
    return (
        -entry.points,
        *(-entry.places.get(p, 0) for p in range(1, depth + 1)),
        *(-entry.sprint_places.get(p, 0) for p in range(1, depth + 1)),
    )


def rank(entries: Iterable[Entry], depth: int, tie: dict[str, int] | None = None) -> list[Entry]:
    """Table order. A full tie goes by `tie` (official order), then by who entered the table first."""
    tie = tie or {}
    return sorted(entries, key=lambda e: (countback_key(e, depth), tie.get(e.id, len(tie))))


def renumber(rows: Iterable[Row], excluded: frozenset[str]) -> list[tuple[int, Row]]:
    """One race or sprint without the excluded teams, places counted again from 1."""
    kept = sorted((r for r in rows if r.team not in excluded), key=lambda r: r.position)
    return list(enumerate(kept, start=1))


def compute_standings(
    rows: Iterable[Row],
    excluded_team_ids: Iterable[str] = (),
    points: Points | None = None,
    *,
    order: Sequence[str] = (),
) -> Standings:
    """Driver and constructor tables for the given results.

    `order` (optional) is the tie order of last resort: ids listed in it come first when points
    and countback are all equal. Pass the official order to reproduce it exactly.
    """
    if points is None:
        raise ValueError("a points system is required")
    excluded = frozenset(excluded_team_ids)
    sessions: dict[tuple[int, str], list[Row]] = defaultdict(list)
    for row in rows:
        sessions[(row.round, row.kind)].append(row)
    rounds = sorted({r for r, _ in sessions})
    tie = {id_: i for i, id_ in enumerate(order)}

    drivers: dict[str, Entry] = {}
    teams: dict[str, Entry] = {}
    depth = 1
    for index, number in enumerate(rounds):
        scored_driver: dict[str, Decimal] = {}
        scored_team: dict[str, Decimal] = {}
        # sprint first: it happens before the Grand Prix, and the GP decides the "latest" team
        for kind in (SPRINT, RACE):
            places = renumber(sessions.get((number, kind), ()), excluded)
            depth = max(depth, len(places))
            for place, row in places:
                d = drivers.setdefault(row.driver, _blank(row.driver, index))
                t = teams.setdefault(row.team, _blank(row.team, index))
                d.team = row.team
                got = points.for_place(kind, place) if row.classified else Decimal(0)
                for entry, scored in ((d, scored_driver), (t, scored_team)):
                    entry.points += got
                    scored[entry.id] = scored.get(entry.id, Decimal(0)) + got
                    if kind == SPRINT and row.classified:
                        entry.sprint_places[place] += 1
                    if kind == RACE and row.classified:
                        entry.places[place] += 1
                        entry.wins += place == 1
                        entry.podiums += place <= 3
        for table, scored in ((drivers, scored_driver), (teams, scored_team)):
            ordered = rank(table.values(), depth, tie)
            for position, entry in enumerate(ordered, start=1):
                entry.position = position
                entry.history_positions.append(position)
                entry.history_points.append(entry.points)
                entry.round_points.append(scored.get(entry.id))

    def final(table):
        return sorted(table.values(), key=lambda e: e.position)

    return Standings(drivers=final(drivers), teams=final(teams), rounds=rounds, excluded=excluded)


def _blank(id_: str, rounds_before: int) -> Entry:
    """A newcomer: absent from the table for the rounds before their first start."""
    return Entry(
        id=id_,
        history_positions=[None] * rounds_before,
        history_points=[Decimal(0)] * rounds_before,
        round_points=[None] * rounds_before,
    )


# ---------- database side ----------


def season_rows(year: int, upto_round: int | None = None) -> list[Row]:
    from .models import Result

    qs = Result.objects.filter(race__season_id=year)
    if upto_round is not None:
        qs = qs.filter(race__round__lte=upto_round)
    return [
        Row(round=r, kind=k, position=p, position_text=t, driver=d, team=tm)
        for r, k, p, t, d, tm in qs.values_list(
            "race__round", "kind", "position", "position_text", "driver__api_id", "team__api_id"
        )
    ]


def season_points(year: int) -> Points:
    from .models import PointsSystem, Season

    season = Season.objects.select_related("points_system").filter(year=year).first()
    system = (season and season.points_system) or PointsSystem.for_season(year)
    if system is None:
        raise LookupError(f"no points system for {year}")
    return Points(race=system.race, sprint=system.sprint)


def official_order(year: int) -> tuple[list[str], list[str]]:
    """The latest official tables of the season, as (driverIds, constructorIds) in order."""
    from .models import OfficialConstructorStanding, OfficialDriverStanding, Race

    last = Race.objects.filter(season_id=year, driver_standings__isnull=False).order_by("-round").first()
    if last is None:
        return [], []
    drivers = (
        OfficialDriverStanding.objects.filter(race=last)
        .order_by("position")
        .values_list("driver__api_id", flat=True)
    )
    teams = (
        OfficialConstructorStanding.objects.filter(race=last)
        .order_by("position")
        .values_list("team__api_id", flat=True)
    )
    return list(drivers), list(teams)


def f15_excluded(year: int) -> list[str]:
    """Who is out of F1.5: the top-4 of the official Constructors' table (auto), or the admin's pick.

    A tie on the 4/5 border in auto mode keeps Jolpica's order; the admin can pin it by hand.
    """
    from .models import F15Settings

    settings = F15Settings.load()
    if settings.mode == F15Settings.Mode.MANUAL:
        return sorted(settings.excluded_teams.values_list("api_id", flat=True))
    return official_order(year)[1][:4]


def standings_for(year: int, excluded: Iterable[str] = ()) -> Standings:
    """Cached tables for a season. The key includes the last sync, so every sync starts afresh."""
    from .services import latest_sync

    excluded = sorted(set(excluded))
    sync = latest_sync()
    key = f"standings:{year}:{','.join(excluded) or '-'}:{sync.pk if sync else 0}"
    found = cache.get(key)
    if found is None:
        driver_order, team_order = official_order(year)
        found = compute_standings(
            season_rows(year), excluded, season_points(year), order=driver_order + team_order
        )
        cache.set(key, found, 60 * 60 * 6)
    return found


def f1_standings(year: int) -> Standings:
    return standings_for(year)


def f15_standings(year: int) -> Standings:
    return standings_for(year, f15_excluded(year))
