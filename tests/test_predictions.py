"""Stage 8: predictions. The full cycle runs on a finished round of the real 2026 snapshot."""

from datetime import timedelta

import pytest
from django.core.cache import cache
from django.core.management import call_command
from django.utils import timezone

from f1data import jolpica
from f1data.models import Driver, Race, Result, Session
from f1data.services import sync_season
from predictions import services
from predictions.models import Prediction
from predictions.services import Outcome
from tests.test_news import make_user

pytestmark = pytest.mark.django_db


@pytest.fixture
def season():
    cache.clear()
    sync_season(2026, jolpica.SnapshotFetcher(2026), full=True)
    return 2026


@pytest.fixture
def clock(monkeypatch):
    """Stop the clock at a given moment: clock(dt)."""

    def set_now(moment):
        monkeypatch.setattr(timezone, "now", lambda: moment)
        return moment

    return set_now


def race22():
    return Race.objects.prefetch_related("sessions").get(season_id=2026, round=22)


def quali(race):
    return race.sessions.get(kind=Session.Kind.QUALIFYING).start


# ---------- pure scoring ----------


def test_scoring_rules():
    real = Outcome(podium=("ver", "nor", "pia"), f15_winner="law")
    assert services.score(("ver", "nor", "pia"), "law", real)[:3] == (18, 3, True)
    assert services.score(("nor", "ver", "pia"), "law", real)[:3] == (2 + 2 + 5 + 3, 1, True)
    points, exact, f15, detail = services.score(("ham", "lec", "ver"), "gas", real)
    assert (points, exact, f15) == (2, 0, False)
    assert detail == {"p1": 0, "p2": 0, "p3": 2, "f15": 0}
    assert services.score(("ham", "lec", "rus"), "law", Outcome(podium=(), f15_winner=None))[0] == 0
    assert services.MAX_POINTS == 18


# ---------- when ----------


def test_deadline_is_qualifying(season, clock):
    race = race22()
    assert services.deadline(race) == quali(race)
    clock(quali(race) - timedelta(minutes=1))
    assert services.open_race() == race
    clock(quali(race) + timedelta(minutes=1))
    assert services.open_race() is None  # closed, and the next round waits for this race
    clock(race.race_start + timedelta(minutes=1))
    assert services.open_race().round == 23


def test_weekend_without_qualifying_closes_at_the_race(season):
    race = race22()
    race.sessions.filter(kind=Session.Kind.QUALIFYING).delete()
    race = race22()
    assert services.deadline(race) == race.race_start


def test_f15_out_is_the_table_before_the_round(season):
    out = services.f15_out(race22())
    assert len(out) == 4 and "mercedes" in out
    assert services.f15_out(Race.objects.get(season_id=2026, round=1)) == []


def test_entrants_come_from_the_previous_race(season):
    grid = services.entrants(race22())
    assert len(grid) >= 20
    assert all(e.team for e in grid)


# ---------- the full cycle on a finished round ----------


def test_full_cycle_on_a_finished_round(season, client, clock):
    race = race22()
    real = services.outcome(race)
    Result.objects.filter(race=race).delete()  # back to the weekend: no results yet
    cache.clear()

    fan, rival = make_user("fan"), make_user("rival")
    clock(quali(race) - timedelta(hours=2))
    exact_pick = [Driver.objects.get(api_id=d) for d in real.podium]
    f15_pick = Driver.objects.get(api_id=real.f15_winner)

    client.force_login(fan)
    page = client.get("/ru/predict/").content.decode()
    assert "Купон" in page and 'name="p1"' in page and race.name in page
    response = client.post(
        "/ru/predict/submit/",
        {
            "p1": exact_pick[0].api_id,
            "p2": exact_pick[1].api_id,
            "p3": exact_pick[2].api_id,
            "f15": f15_pick.api_id,
        },
    )
    assert response.status_code == 302
    assert "Прогноз принят" in client.get("/ru/predict/").content.decode()

    # the rival swaps P1 and P2 and misses F1.5 (picks a driver from the same allowed list)
    other = next(
        e.driver
        for e in services.entrants(race)
        if e.driver != f15_pick and e.team.api_id not in services.f15_out(race)
    )
    services.save_prediction(rival, race, exact_pick[1], exact_pick[0], exact_pick[2], other)

    # before the deadline nobody sees the other picks
    round_page = client.get("/ru/predict/2026/22/").content.decode()
    assert "rival" not in round_page and "Прогнозов: 2" in round_page

    # an edit before the deadline changes the same prediction
    client.post(
        "/ru/predict/submit/",
        {
            "p1": exact_pick[0].api_id,
            "p2": exact_pick[1].api_id,
            "p3": exact_pick[2].api_id,
            "f15": f15_pick.api_id,
        },
    )
    assert Prediction.objects.filter(user=fan, race=race).count() == 1
    assert "Прогноз изменён" in client.get("/ru/predict/").content.decode()

    # qualifying starts: closed, on the server too
    clock(quali(race) + timedelta(minutes=5))
    response = client.post(
        "/ru/predict/submit/",
        {
            "p1": exact_pick[2].api_id,
            "p2": exact_pick[1].api_id,
            "p3": exact_pick[0].api_id,
            "f15": f15_pick.api_id,
        },
        follow=True,
    )
    assert "Приём прогнозов на этот этап закрыт" in response.content.decode()
    assert Prediction.objects.get(user=fan, race=race).p1 == exact_pick[0]
    with pytest.raises(services.Closed):
        services.save_prediction(fan, race, *exact_pick, f15_pick)
    assert "rival" in client.get("/ru/predict/2026/22/").content.decode()  # picks open now

    # the results arrive with the next sync, and scoring runs by itself
    clock(race.race_start + timedelta(hours=3))
    sync_season(2026, jolpica.SnapshotFetcher(2026), full=True)
    mine, theirs = Prediction.objects.get(user=fan), Prediction.objects.get(user=rival)
    assert (mine.points, mine.exact, mine.f15_hit) == (18, 3, True)
    assert (theirs.points, theirs.exact, theirs.f15_hit) == (2 + 2 + 5, 1, False)

    table = services.leaderboard(2026)
    assert [(s.rank, s.username, s.points) for s in table] == [(1, "fan", 18), (2, "rival", 9)]
    page = client.get("/ru/predict/2026/22/").content.decode()
    assert 'class="pick x5"' in page and "fan" in page
    assert ">18<" in client.get("/ru/predict/table/").content.decode()
    assert ">18<" in client.get("/ru/predict/u/fan/").content.decode()


# ---------- the coupon and its checks ----------


@pytest.fixture
def open_weekend(season, clock):
    race = race22()
    clock(quali(race) - timedelta(days=1))
    return race


def podium_ids(race, n=4):
    allowed = [e for e in services.entrants(race) if e.team.api_id not in services.f15_out(race)]
    return [e.driver.api_id for e in allowed[:n]]


def test_same_driver_twice_is_refused(open_weekend, client):
    a, _b, c, d = podium_ids(open_weekend)
    client.force_login(make_user("fan"))
    response = client.post("/ru/predict/submit/", {"p1": a, "p2": a, "p3": c, "f15": d})
    assert response.status_code == 400
    assert "Один пилот не может занять два места" in response.content.decode()
    assert not Prediction.objects.exists()


def test_f15_winner_cannot_be_from_a_top_team(open_weekend, client):
    a, b, c, _d = podium_ids(open_weekend)
    top = next(
        e.driver.api_id
        for e in services.entrants(open_weekend)
        if e.team.api_id in services.f15_out(open_weekend)
    )
    client.force_login(make_user("fan"))
    assert client.post("/ru/predict/submit/", {"p1": a, "p2": b, "p3": c, "f15": top}).status_code == 400
    assert client.post("/ru/predict/submit/", {"p1": a, "p2": b, "p3": "nobody", "f15": a}).status_code == 400


def test_guests_are_asked_to_sign_in(open_weekend, client):
    page = client.get("/ru/predict/").content.decode()
    assert "Войти и сделать прогноз" in page and 'name="p1"' not in page
    a, b, c, d = podium_ids(open_weekend)
    response = client.post("/ru/predict/submit/", {"p1": a, "p2": b, "p3": c, "f15": d})
    assert response.status_code == 302 and "/accounts/login/" in response["Location"]


def test_closed_weekend_shows_the_stamp(season, client, clock):
    race = race22()
    clock(quali(race) + timedelta(hours=1))
    page = client.get("/ru/predict/").content.decode()
    assert "Приём закрыт" in page and 'name="p1"' not in page


def test_offseason(season, client, clock):
    clock(Race.objects.get(season_id=2026, round=23).race_start + timedelta(days=2))
    assert "Купоны не принимаются" in client.get("/ru/predict/").content.decode()


def test_no_data_at_all(client):
    assert client.get("/ru/predict/").status_code == 200
    assert client.get("/ru/predict/table/").status_code == 404


# ---------- tables and profiles ----------


def test_equal_scores_share_a_rank(season):
    race = race22()
    grid = [e.driver for e in services.entrants(race)]
    for name, points, exact in (("a", 10, 1), ("b", 10, 1), ("c", 10, 0), ("d", 4, 0)):
        Prediction.objects.create(
            user=make_user(name),
            race=race,
            p1=grid[0],
            p2=grid[1],
            p3=grid[2],
            f15=grid[3],
            points=points,
            exact=exact,
        )
    table = services.leaderboard(2026)
    assert [(s.rank, s.username) for s in table] == [(1, "a"), (1, "b"), (3, "c"), (4, "d")]
    assert len(services.leaderboard(2026, limit=2)) == 2


def test_round_page_shares_ranks(season, client, clock):
    race = race22()
    grid = [e.driver for e in services.entrants(race)]
    for name in ("a", "b"):
        Prediction.objects.create(
            user=make_user(name),
            race=race,
            p1=grid[0],
            p2=grid[1],
            p3=grid[2],
            f15=grid[3],
            points=5,
            exact=1,
        )
    page = client.get("/ru/predict/2026/22/").content.decode()
    assert page.count('<span class="plate p1">1</span>') == 2


def test_profile_hides_open_picks_from_others(open_weekend, client):
    fan = make_user("fan")
    a, b, c, d = podium_ids(open_weekend)
    services.save_prediction(fan, open_weekend, *[Driver.objects.get(api_id=x) for x in (a, b, c, d)])
    page = client.get("/ru/predict/u/fan/").content.decode()
    assert "Откроется со стартом квалификации" in page
    client.force_login(fan)
    assert 'class="picks"' in client.get("/ru/predict/u/fan/").content.decode()
    assert client.get("/ru/predict/u/nobody/").status_code == 404


def test_seed_predictions(season, settings):
    settings.DEBUG = True
    for name in ("reader", "author"):
        make_user(name)
    call_command("seed_predictions")
    assert Prediction.objects.count() == 8
    assert not Prediction.objects.filter(points__isnull=True).exists()
    for p in Prediction.objects.select_related("race", "f15"):
        team = Result.objects.get(race=p.race, driver=p.f15, kind=Result.Kind.RACE).team.api_id
        assert team not in services.f15_out(p.race)  # a real F1.5 candidate
    call_command("seed_predictions")
    assert Prediction.objects.count() == 8  # nothing twice


def test_sync_never_breaks_on_a_bad_listener(season, monkeypatch):
    def boom(*args, **kwargs):
        raise RuntimeError("scoring exploded")

    monkeypatch.setattr(services, "score_rounds", boom)
    log = sync_season(2026, jolpica.SnapshotFetcher(2026), full=True)
    assert log.status == "ok"
