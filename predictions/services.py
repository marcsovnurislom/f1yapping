"""Predictions: when they are open, what can be picked, how they are scored, the leaderboards.

Rules (from the brief): before every round a signed-in user picks P1, P2, P3 of the Grand Prix
and the F1.5 winner. Picks close when qualifying starts. After the results are synced:
  exact place +5; a driver on the podium but in another place +2; the F1.5 winner +3.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from django.db import transaction
from django.db.models import Count, Q, Sum
from django.utils import timezone

from f1data.models import Driver, F15Settings, OfficialConstructorStanding, Race, Result, Session, Team

from .models import Prediction

EXACT, PODIUM, F15 = 5, 2, 3
MAX_POINTS = 3 * EXACT + F15


class Closed(Exception):
    """The round no longer takes predictions (qualifying has started)."""


# ---------- when ----------


def deadline(race: Race) -> datetime:
    """Qualifying start; a weekend without a known qualifying session closes at the race start."""
    quali = next((s for s in race.sessions.all() if s.kind == Session.Kind.QUALIFYING), None)
    return quali.start if quali else race.race_start


def is_open(race: Race, now: datetime | None = None) -> bool:
    return (now or timezone.now()) < deadline(race)


def next_race(now: datetime | None = None) -> Race | None:
    """The coming race weekend (its race not started yet), whether or not picks are still open."""
    now = now or timezone.now()
    return (
        Race.objects.filter(race_start__gt=now)
        .select_related("circuit")
        .prefetch_related("sessions")
        .order_by("race_start")
        .first()
    )


def open_race(now: datetime | None = None) -> Race | None:
    """One weekend at a time: the next race, while its qualifying has not started."""
    race = next_race(now)
    return race if race and is_open(race, now) else None


# ---------- what can be picked ----------


def f15_out(race: Race) -> list[str]:
    """Teams out of F1.5 for this round: the admin's pick, or the top-4 of the official
    Constructors' table as it stood before the round (what the user saw when predicting)."""
    settings = F15Settings.load()
    if settings.mode == F15Settings.Mode.MANUAL:
        return sorted(settings.excluded_teams.values_list("api_id", flat=True))
    before = (
        Race.objects.filter(constructor_standings__isnull=False)
        .filter(Q(season_id=race.season_id, round__lt=race.round) | Q(season_id__lt=race.season_id))
        .order_by("-season_id", "-round")
        .first()
    )
    if before is None:
        return []
    return list(
        OfficialConstructorStanding.objects.filter(race=before)
        .order_by("position")
        .values_list("team__api_id", flat=True)[:4]
    )


@dataclass(frozen=True)
class Entrant:
    driver: Driver
    team: Team | None


def entrants(race: Race) -> list[Entrant]:
    """Who is expected on the grid: the entry list of the latest race before this one
    (this season, else the season before), grouped by team. Empty before anyone has raced."""
    before = (
        Race.objects.filter(results__kind=Result.Kind.RACE)
        .filter(Q(season_id=race.season_id, round__lt=race.round) | Q(season_id__lt=race.season_id))
        .order_by("-season_id", "-round")
        .first()
    )
    if before is None:
        return []
    rows = Result.objects.filter(race=before, kind=Result.Kind.RACE).select_related("driver", "team")
    found = [Entrant(r.driver, r.team) for r in rows]
    return sorted(found, key=lambda e: ((e.team.display_name if e.team else "~"), e.driver.family_name))


# ---------- scoring ----------


@dataclass(frozen=True)
class Outcome:
    podium: tuple[str, ...]  # driverIds of P1, P2, P3
    f15_winner: str | None


def outcome(race: Race) -> Outcome | None:
    """The real podium and the F1.5 winner of a round; None until the race results are in."""
    rows = list(
        Result.objects.filter(race=race, kind=Result.Kind.RACE)
        .select_related("driver", "team")
        .order_by("position")
    )
    if not rows:
        return None
    out = set(f15_out(race))
    podium = tuple(r.driver.api_id for r in rows if r.position <= 3 and r.position_text.isdigit())
    winner = next(
        (r.driver.api_id for r in rows if r.team.api_id not in out and r.position_text.isdigit()), None
    )
    return Outcome(podium=podium, f15_winner=winner)


def score(picks: tuple[str, str, str], f15_pick: str, result: Outcome) -> tuple[int, int, bool, dict]:
    """Pure scoring: (points, exact places, F1.5 hit, per-pick breakdown)."""
    points = exact = 0
    detail = {}
    for place, driver in enumerate(picks, start=1):
        if place <= len(result.podium) and result.podium[place - 1] == driver:
            got, exact = EXACT, exact + 1
        elif driver in result.podium:
            got = PODIUM
        else:
            got = 0
        points += got
        detail[f"p{place}"] = got
    f15_hit = result.f15_winner is not None and f15_pick == result.f15_winner
    detail["f15"] = F15 if f15_hit else 0
    return points + detail["f15"], exact, f15_hit, detail


def score_race(race: Race, now: datetime | None = None) -> int:
    """(Re)score every prediction of one round. Returns how many were scored."""
    result = outcome(race)
    if result is None:
        return 0
    now = now or timezone.now()
    done = 0
    with transaction.atomic():
        for p in (
            Prediction.objects.filter(race=race).select_related("p1", "p2", "p3", "f15").select_for_update()
        ):
            points, exact, f15_hit, detail = score(
                (p.p1.api_id, p.p2.api_id, p.p3.api_id), p.f15.api_id, result
            )
            p.points, p.exact, p.f15_hit, p.breakdown, p.scored_at = points, exact, f15_hit, detail, now
            p.save(update_fields=["points", "exact", "f15_hit", "breakdown", "scored_at"])
            done += 1
    return done


def score_rounds(year: int, rounds) -> int:
    races = Race.objects.filter(season_id=year, round__in=list(rounds), predictions__isnull=False).distinct()
    return sum(score_race(race) for race in races)


# ---------- saving ----------


def save_prediction(
    user, race: Race, p1: Driver, p2: Driver, p3: Driver, f15: Driver, now=None
) -> Prediction:
    """Create or change the user's prediction. The deadline is checked here, on the server."""
    if not is_open(race, now):
        raise Closed
    prediction, _created = Prediction.objects.update_or_create(
        user=user,
        race=race,
        defaults={"p1": p1, "p2": p2, "p3": p3, "f15": f15, "points": None, "scored_at": None},
    )
    return prediction


# ---------- leaderboards ----------


@dataclass
class Standing:
    rank: int
    user_id: int
    username: str
    points: int
    exact: int
    f15: int
    rounds: int


def leaderboard(season: int, race: Race | None = None, limit: int | None = None) -> list[Standing]:
    """Season (or one round) table of predictors. Ties: more exact places, then more F1.5 hits;
    equal on all three = the same rank."""
    qs = Prediction.objects.filter(points__isnull=False)
    qs = qs.filter(race=race) if race else qs.filter(race__season_id=season)
    rows = (
        qs.values("user_id", "user__username")
        .annotate(
            total=Sum("points"),
            exact_n=Sum("exact"),
            f15_n=Count("pk", filter=Q(f15_hit=True)),
            rounds_n=Count("pk"),
        )
        .order_by("-total", "-exact_n", "-f15_n", "user__username")
    )
    table: list[Standing] = []
    for i, r in enumerate(rows, start=1):
        key = (r["total"], r["exact_n"], r["f15_n"])
        prev = table[-1] if table else None
        rank = prev.rank if prev and (prev.points, prev.exact, prev.f15) == key else i
        table.append(
            Standing(
                rank, r["user_id"], r["user__username"], r["total"], r["exact_n"], r["f15_n"], r["rounds_n"]
            )
        )
        if limit and len(table) >= limit:
            break
    return table


def place_of(user, season: int) -> Standing | None:
    return next((s for s in leaderboard(season) if s.user_id == user.pk), None)
