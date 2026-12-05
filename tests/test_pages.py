"""Stage 4: standings, schedule, round, driver and team pages on the real 2026 snapshot."""

from datetime import UTC, datetime, timedelta

import pytest
from django.core.cache import cache
from django.utils import translation

from core.navigation import build_nav
from f1data import jolpica
from f1data.models import Race, Session
from f1data.selectors import calendar, current_season, next_event, podiums
from f1data.services import sync_season

pytestmark = pytest.mark.django_db


@pytest.fixture
def season():
    cache.clear()
    sync_season(2026, jolpica.SnapshotFetcher(2026), full=True)
    return 2026


def html(client, url, **headers):
    response = client.get(url, **headers)
    assert response.status_code == 200, url
    return response.content.decode()


# ---------- standings ----------


def test_f1_table(season, client):
    page = html(client, "/ru/standings/f1/")
    assert "ANTONELLI" in page.upper() and ">427<" in page
    assert page.count('class="plate') >= 22  # everyone who started a race this season
    assert "Сезон 2026, этапов позади: 22" in page
    assert 'class="plate p1"' in page


def test_constructors_view_and_htmx_partial(season, client):
    page = html(client, "/ru/standings/f1/?view=constructors")
    assert ">709<" in page  # Mercedes
    partial = html(client, "/ru/standings/f1/?view=constructors", HTTP_HX_REQUEST="true")
    assert partial.lstrip().startswith('<div id="standings">')
    assert "<html" not in partial
    assert 'hx-push-url="true"' in partial


def test_unknown_view_falls_back_to_drivers(season, client):
    assert "Личный зачёт пилотов" in html(client, "/ru/standings/f1/?view=nonsense")


def test_f15_table_names_who_is_left_out(season, client):
    page = html(client, "/ru/standings/f15/")
    for team in ("Ferrari", "McLaren", "Mercedes", "Red Bull"):
        assert team in page
    assert "Собрать свой чемпионат в Лаборатории" in page
    first_row = page.split("<tbody>")[1].split("</tr>")[0]
    assert "LAWSON" in first_row.upper()


def test_standings_without_data(client):
    page = html(client, "/ru/standings/f15/")
    assert "Таблица пока пустая" in page


def test_standings_pages_are_light_on_queries(season, client, django_assert_max_num_queries):
    client.get("/ru/standings/f1/")  # warm the cache
    with django_assert_max_num_queries(12):
        client.get("/ru/standings/f1/")


# ---------- schedule ----------


def test_calendar_states(season):
    race23 = Race.objects.get(season_id=2026, round=23)
    before = calendar(2026, now=race23.race_start - timedelta(days=3))
    states = {r["race"].round: r["state"] for r in before}
    assert states[22] == "past" and states[23] == "current"
    assert all(states[n] == "past" for n in range(1, 23))
    after = calendar(2026, now=race23.race_start + timedelta(days=2))
    assert {r["state"] for r in after} == {"past"}
    assert before[-1]["sessions"][0].kind == Session.Kind.FP1


def test_schedule_page(season, client):
    page = html(client, "/ru/schedule/")
    assert 'class="bug"' not in page  # no next-event strip on the schedule
    assert "Abu Dhabi Grand Prix" in page or "Межсезонье" in page


def test_schedule_offseason(client):
    page = html(client, "/ru/schedule/")
    assert "Межсезонье" in page
    assert "Ещё ни одной гонки" in html(client, "/ru/schedule/past/")


def test_past_rounds_with_podium_and_f15_winner(season, client):
    found = podiums(2026, {"mercedes", "ferrari", "red_bull", "mclaren"})
    assert len(found) == 22
    assert [r.driver.api_id for r in found[22]["top3"]] == ["antonelli", "russell", "piastri"]
    assert found[22]["f15"].driver.api_id == "lawson"
    page = html(client, "/ru/schedule/past/")
    assert page.count('class="ticket"') == 22
    assert page.index("Qatar Grand Prix") < page.index("Australian Grand Prix")  # latest first


def test_round_page(season, client):
    page = html(client, "/ru/schedule/2026/22/")
    assert "Qatar Grand Prix" in page
    assert 'id="race"' in page and 'id="qualifying"' in page and 'id="sprint"' not in page
    assert "Время кругов Jolpica ещё не опубликовала" in page  # Qatar qualifying came without times
    assert '<span class="none out">R</span>' in page  # a retirement has no F1.5 place either
    sprint_round = html(client, "/ru/schedule/2026/2/")
    assert 'id="sprint"' in sprint_round and ">Q3<" in sprint_round


def test_future_round_and_missing_round(season, client):
    assert "Результатов пока нет" in html(client, "/ru/schedule/2026/23/")
    assert client.get("/ru/schedule/2026/40/").status_code == 404


# ---------- drivers and teams ----------


def test_driver_pages(season, client):
    page = html(client, "/ru/drivers/antonelli/")
    assert "F1: 1-е место" in page and "В F1.5 не пускают" in page
    lawson = html(client, "/ru/drivers/lawson/")
    assert "F1.5: 1-е место" in lawson
    assert lawson.count("<li title=") == 22  # a bar per round
    assert client.get("/ru/drivers/nobody/").status_code == 404


def test_team_pages(season, client):
    page = html(client, "/ru/teams/rb/")
    assert "F1.5: 1-е место" in page and "LAWSON" in page.upper()
    assert "В F1.5 не участвует" in html(client, "/ru/teams/ferrari/")
    assert client.get("/ru/teams/nobody/").status_code == 404


def test_driver_page_without_season(client):
    from f1data.models import Driver

    Driver.objects.create(api_id="ghost", given_name="Ghost", family_name="Rider")
    assert client.get("/ru/drivers/ghost/").status_code == 404


def test_pages_in_english(season, client):
    assert "Drivers’ standings" in html(client, "/en/standings/f1/")
    assert "Past rounds" in html(client, "/en/schedule/past/")


# ---------- next-event strip and navigation ----------


def test_next_event_states(season):
    race = Race.objects.get(season_id=2026, round=23)
    fp1 = race.sessions.get(kind=Session.Kind.FP1).start
    upcoming = next_event(fp1 - timedelta(hours=1))
    assert upcoming["state"] == "upcoming" and upcoming["round"] == 23 and upcoming["session_start"] == fp1
    live = next_event(fp1 + timedelta(minutes=10))
    assert live["state"] == "live"
    assert next_event(race.race_start + timedelta(hours=2, minutes=30))["state"] == "finished"
    assert next_event(race.race_start + timedelta(days=1)) == {"state": "offseason"}
    assert next_event(datetime(2026, 1, 1, tzinfo=UTC))["round"] == 1


def test_current_season(season):
    assert current_season() == 2026


def test_nav_points_to_the_real_pages_now():
    translation.activate("ru")
    urls = {i["slug"]: i["url"] for i in build_nav(None)}
    assert urls["f1"] == "/ru/standings/f1/"
    assert urls["f15"] == "/ru/standings/f15/"
    assert urls["schedule"] == "/ru/schedule/"
    assert urls["lab"] == "/ru/soon/lab/"
