from decimal import Decimal

import pytest
from django.core.cache import cache

from f1data import jolpica
from f1data.models import (
    F15Settings,
    OfficialConstructorStanding,
    OfficialDriverStanding,
    PointsSystem,
    Race,
    Team,
)
from f1data.services import sync_season
from f1data.standings import (
    RACE,
    SPRINT,
    Points,
    Row,
    compute_standings,
    countback_key,
    f1_standings,
    f15_excluded,
    f15_standings,
    official_order,
    season_points,
    season_rows,
    standings_for,
)

POINTS = Points(race=[25, 18, 15, 12, 10, 8, 6, 4, 2, 1], sprint=[8, 7, 6, 5, 4, 3, 2, 1])


def race(round_, *finish, kind=RACE):
    """finish: (driver, team) or (driver, team, position_text), in the official order."""
    rows = []
    for position, item in enumerate(finish, start=1):
        driver, team, *text = item
        rows.append(Row(round_, kind, position, text[0] if text else str(position), driver, team))
    return rows


def table(standings, attr="drivers"):
    return [(e.id, e.points) for e in getattr(standings, attr)]


# ---------- the pure function, on synthetic results ----------


def test_official_championship_is_plain_points():
    rows = race(1, ("ver", "rbr"), ("nor", "mcl"), ("alb", "wil"))
    s = compute_standings(rows, (), POINTS)
    assert table(s) == [("ver", 25), ("nor", 18), ("alb", 15)]
    assert table(s, "teams") == [("rbr", 25), ("mcl", 18), ("wil", 15)]


def test_excluded_teams_vanish_and_places_are_renumbered():
    rows = race(1, ("ver", "rbr"), ("nor", "mcl"), ("alb", "wil"), ("gas", "alp"))
    s = compute_standings(rows, {"rbr", "mcl"}, POINTS)
    assert table(s) == [("alb", 25), ("gas", 18)]
    assert table(s, "teams") == [("wil", 25), ("alp", 18)]
    assert s.drivers[0].wins == 1
    assert s.excluded == frozenset({"rbr", "mcl"})


def test_retirements_and_disqualification_score_nothing():
    rows = race(1, ("a", "t1"), ("b", "t2", "D"), ("c", "t3"), ("d", "t4", "R"), ("e", "t5", "W"))
    s = compute_standings(rows, {"t1"}, POINTS)
    points = dict(table(s))
    assert points == {"c": 18, "b": 0, "d": 0, "e": 0}  # b keeps place 1 on paper, but no points
    assert s.drivers[0].id == "c"
    assert s.drivers[0].wins == 0  # P2 after renumbering, not a win


def test_team_points_follow_the_car_not_the_driver():
    rows = race(1, ("law", "rbr"), ("tsu", "rb")) + race(2, ("tsu", "rbr"), ("law", "rb"))
    s = compute_standings(rows, (), POINTS)
    assert dict(table(s, "teams")) == {"rbr": 50, "rb": 36}
    drivers = {e.id: e for e in s.drivers}
    assert drivers["tsu"].team == "rbr"  # the latest team
    assert drivers["law"].team == "rb"
    f15 = compute_standings(rows, {"rbr"}, POINTS)
    assert dict(table(f15)) == {"tsu": 25, "law": 25}  # each won once for rb


def test_sprint_points():
    rows = race(1, ("a", "t1"), ("b", "t2"), kind=SPRINT) + race(1, ("b", "t2"), ("a", "t1"))
    s = compute_standings(rows, (), POINTS)
    assert dict(table(s)) == {"a": 26, "b": 32}
    assert s.rounds == [1]
    assert s.drivers[0].round_points == [Decimal(32)]


def test_equal_points_more_wins_ahead():
    # a: one win (25). b: P2 + sprint P2 (18 + 7 = 25), and b enters the table first (sprint).
    rows = race(1, ("s1", "t9"), ("b", "t2"), kind=SPRINT)
    rows += race(1, ("a", "t1"), ("b", "t2"))
    s = compute_standings(rows, (), POINTS)
    a, b = (next(e for e in s.drivers if e.id == k) for k in "ab")
    assert a.points == b.points == 25
    assert a.position < b.position


def test_equal_points_and_wins_more_second_places_ahead():
    # a: P2 + P7 = 18 + 6 = 24. b: P4 + P4 = 24. Neither won; a has a 2nd place.
    rows = race(1, ("s1", "t9"), *[(f"f{i}", "t9") for i in range(7)], ("b", "t2"), kind=SPRINT)  # b first in
    rows += race(1, ("x1", "t3"), ("a", "t1"), ("y1", "t4"), ("b", "t2"))
    rows += race(
        2, ("x2", "t3"), ("y2", "t4"), ("z2", "t5"), ("b", "t2"), ("w2", "t6"), ("v2", "t7"), ("a", "t1")
    )
    s = compute_standings(rows, (), POINTS)
    a, b = (next(e for e in s.drivers if e.id == k) for k in "ab")
    assert a.points == b.points == 24
    assert (a.wins, b.wins) == (0, 0)
    assert a.position == b.position - 1


def test_full_tie_keeps_official_order_when_given():
    rows = race(1, ("a", "t1"), ("b", "t2", "R"), ("c", "t3", "R"))
    assert [e.id for e in compute_standings(rows, (), POINTS).drivers] == ["a", "b", "c"]
    s = compute_standings(rows, (), POINTS, order=["a", "c", "b"])
    assert [e.id for e in s.drivers] == ["a", "c", "b"]


def test_sprint_places_break_a_tie_after_gp_places():
    rows = race(1, ("x", "t0"), ("b", "t2", "R"), ("a", "t1", "R"))
    rows += race(1, *[(f"s{i}", "t0") for i in range(8)], ("b", "t2"), ("a", "t1"), kind=SPRINT)
    s = compute_standings(rows, (), POINTS)
    assert [e.id for e in s.drivers if e.id in "ab"] == ["b", "a"]
    rows = rows[:3] + race(1, *[(f"s{i}", "t0") for i in range(8)], ("a", "t1"), ("b", "t2"), kind=SPRINT)
    s = compute_standings(rows, (), POINTS)
    assert [e.id for e in s.drivers if e.id in "ab"] == ["a", "b"]


def test_history_for_the_dynamics_chart():
    rows = race(1, ("a", "t1"), ("b", "t2")) + race(2, ("c", "t3"), ("b", "t2"), ("a", "t1"))
    rows += race(3, ("b", "t2"), ("c", "t3"), ("a", "t1"))
    s = compute_standings(rows, (), POINTS)
    by_id = {e.id: e for e in s.drivers}
    assert s.rounds == [1, 2, 3]
    assert by_id["b"].history_points == [18, 36, 61]
    assert by_id["b"].history_positions == [2, 2, 1]
    assert by_id["b"].change == 1
    assert by_id["c"].history_positions == [None, 3, 3]  # absent before the first start
    assert by_id["c"].round_points == [None, 25, 18]
    assert by_id["a"].history_positions == [1, 1, 2]
    assert by_id["a"].change == -1
    assert s.leader_points == 61


def test_newcomer_change_is_none():
    s = compute_standings(race(1, ("a", "t1")) + race(2, ("b", "t2"), ("a", "t1")), (), POINTS)
    assert {e.id: e.change for e in s.drivers} == {"a": 0, "b": None}


def test_everyone_excluded_and_nothing_raced():
    rows = race(1, ("a", "t1"))
    s = compute_standings(rows, {"t1"}, POINTS)
    assert (s.drivers, s.teams) == ([], [])
    assert s.leader_points == 0
    assert compute_standings([], (), POINTS).rounds == []


def test_points_system_required():
    with pytest.raises(ValueError):
        compute_standings([], ())


def test_points_beyond_the_table_are_zero():
    assert POINTS.for_place(RACE, 11) == 0
    assert POINTS.for_place(SPRINT, 8) == 1
    assert POINTS.for_place(SPRINT, 9) == 0
    assert Points(race=[9, 6, 4, 3, 2, 1]).for_place(RACE, 1) == 9  # 1990s systems work too


# ---------- the real 2026 season ----------


@pytest.fixture
def season(db):
    cache.clear()
    sync_season(2026, jolpica.SnapshotFetcher(2026), full=True)
    return 2026


def test_official_tables_reproduced_after_every_round(season):
    """The core promise: summing per-race points reproduces Jolpica's tables, round by round.

    Points must match for everyone, always. Positions must match for everyone who is not in a
    full tie (same points, same countback: in 2026 that only happens to zero-point drivers who
    did not finish in round 1, where the official order is arbitrary).
    """
    points = season_points(season)
    rows = season_rows(season)
    checked = 0
    for race_ in Race.objects.filter(season_id=season, driver_standings__isnull=False).distinct():
        s = compute_standings([r for r in rows if r.round <= race_.round], (), points)
        depth = 30
        for entries, official in (
            (
                s.drivers,
                OfficialDriverStanding.objects.filter(race=race_).values_list(
                    "driver__api_id", "position", "points"
                ),
            ),
            (
                s.teams,
                OfficialConstructorStanding.objects.filter(race=race_).values_list(
                    "team__api_id", "position", "points"
                ),
            ),
        ):
            mine = {e.id: e for e in entries}
            official = list(official)
            assert {i for i, _, _ in official} == set(mine), race_.round
            keys = [countback_key(e, depth) for e in entries]
            for api_id, position, pts in official:
                entry = mine[api_id]
                assert entry.points == pts, (race_.round, api_id)
                if keys.count(countback_key(entry, depth)) == 1:
                    assert entry.position == position, (race_.round, api_id)
                checked += 1
    assert checked > 22 * 30


def test_final_table_matches_exactly_with_official_tie_order(season):
    s = f1_standings(season)
    drivers, teams = official_order(season)
    assert [e.id for e in s.drivers] == drivers
    assert [e.id for e in s.teams] == teams
    assert s.drivers[0].id == "antonelli" and s.drivers[0].points == 427


def test_f15_auto_drops_the_top_four(season):
    assert f15_excluded(season) == ["mercedes", "ferrari", "red_bull", "mclaren"]
    s = f15_standings(season)
    assert not {e.id for e in s.teams} & s.excluded
    assert len(s.teams) == 7
    # every remaining team's points equal the sum of its drivers' points within those teams
    assert sum(e.points for e in s.teams) == sum(e.points for e in s.drivers)
    # the F1.5 race winners are the best-placed non-top-4 car of each GP
    assert sum(e.wins for e in s.drivers) == 22
    assert s.drivers[0].id == "lawson"


def test_f15_manual_mode(season):
    settings = F15Settings.load()
    settings.mode = F15Settings.Mode.MANUAL
    settings.save()
    settings.excluded_teams.set(Team.objects.filter(api_id__in=["mercedes", "rb"]))
    assert f15_excluded(season) == ["mercedes", "rb"]
    s = f15_standings(season)
    assert {"mercedes", "rb"}.isdisjoint(e.id for e in s.teams)


def test_f1x_any_set_and_order_insensitive_cache(season, django_assert_num_queries):
    a = standings_for(season, ["ferrari", "mercedes"])
    with django_assert_num_queries(1):  # only the "latest sync" lookup; the tables come from the cache
        b = standings_for(season, ["mercedes", "ferrari", "mercedes"])
    assert [e.id for e in a.drivers] == [e.id for e in b.drivers]


def test_cache_is_dropped_by_a_new_sync(season):
    first = standings_for(season)
    sync_season(season, jolpica.SnapshotFetcher(season), full=True)
    assert standings_for(season) is not first


def test_no_points_system_is_an_error(db):
    PointsSystem.objects.all().delete()
    with pytest.raises(LookupError):
        season_points(2026)


def test_season_without_standings_has_empty_f15(db):
    assert official_order(2031) == ([], [])
    assert f15_excluded(2031) == []
    assert season_rows(2031, upto_round=3) == []
