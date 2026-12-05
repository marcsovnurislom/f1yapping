"""Stage 7: Лаборатория F1.X and the season dynamics chart, on the real 2026 snapshot."""

import json
from io import BytesIO

import pytest
from django.core.cache import cache
from PIL import Image

from f1data import jolpica
from f1data import lab as f1x
from f1data.models import Season
from f1data.services import sync_season
from f1data.standings import compute_standings, f15_excluded, season_points, season_rows, standings_for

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


def first_row(page):
    return page.split("<tbody>")[1].split("</tr>")[0]


# ---------- pure helpers ----------


def test_parse_exclude_keeps_known_ids_in_official_order():
    known = ["mercedes", "ferrari", "red_bull", "haas"]
    assert f1x.parse_exclude("haas, mercedes,,nobody,haas", known) == ["mercedes", "haas"]
    assert f1x.parse_exclude("", known) == [] and f1x.parse_exclude(None, known) == []


def test_circuit_codes_and_chip_ink():
    assert f1x.circuit_code("monza") == "MZA"
    assert f1x.circuit_code("new_track_2030") == "NEW"
    assert f1x.ink_on("#FFF200") == "#000" and f1x.ink_on("#1d2cf3") == "#fff"
    assert f1x.ink_on("oops") == "#000"


# ---------- the link opens the same calculation ----------


def test_exclude_link_reproduces_the_calculation(season, client):
    excluded = ["ferrari", "mercedes"]
    direct = compute_standings(season_rows(2026), excluded, season_points(2026))
    page = html(client, "/ru/lab/?exclude=mercedes,ferrari")
    leader = direct.drivers[0]
    assert f">{int(leader.points)}<" in first_row(page)
    # the same world in any order, with junk, is the same URL-state
    again = html(client, "/ru/lab/?exclude=ferrari,nobody,mercedes")
    assert first_row(again) == first_row(page)
    assert 'value="http://testserver/ru/lab/?exclude=mercedes,ferrari"' in page


def test_f15_preset_is_the_f15_table(season, client):
    page = html(client, "/ru/lab/?exclude=" + ",".join(f15_excluded(2026)))
    f15 = html(client, "/ru/standings/f15/")
    assert "LAWSON" in first_row(page).upper() and "LAWSON" in first_row(f15).upper()
    assert 'aria-current="true">F1.5<' in page


def test_lab_without_exclusions_is_f1(season, client):
    page = html(client, "/ru/lab/")
    assert "В мире, где все на месте, чемпионат ведёт" in page  # 22 of 23 rounds done
    assert 'aria-current="true">F1<' in page
    assert ">427<" in first_row(html(client, "/ru/standings/f1/"))


def test_headline_names_few_teams_and_counts_many(season):
    standings = standings_for(2026, ["mercedes", "ferrari"])
    two = f1x.headline(standings, ["Mercedes", "Ferrari"], 11, complete=False)
    assert two.startswith("В мире без Mercedes и Ferrari чемпионат ведёт")
    many = f1x.headline(standings, list("ABCDEF"), 11, complete=True)
    assert many.startswith("В мире без 6 из 11 команд чемпион — ")


def test_finished_season_crowns_a_champion(season, client):
    Season.objects.filter(year=2026).update(rounds=22)
    assert " чемпион — " in html(client, "/ru/lab/?exclude=mercedes")


def test_chips_toggle_teams(season, client):
    page = html(client, "/ru/lab/?exclude=mercedes")
    assert 'href="?" class="tchip out"' in page  # Mercedes goes back in
    assert 'href="?exclude=mercedes,ferrari" class="tchip"' in page  # Ferrari goes out too


def test_lab_compares_with_real_f1(season, client):
    page = html(client, "/ru/lab/?exclude=mercedes,ferrari,red_bull,mclaren")
    assert "В F1" in page and 'class="was">P' in page
    assert "В настоящей F1 он" in page


def test_everyone_excluded(season, client):
    everyone = "mercedes,ferrari,red_bull,mclaren,rb,alpine,haas,audi,williams,aston_martin,cadillac"
    assert "Гонку отменили" in html(client, f"/ru/lab/?exclude={everyone}")


def test_lab_htmx_swaps_the_whole_experiment(season, client):
    part = html(client, "/ru/lab/?exclude=haas", HTTP_HX_REQUEST="true", HTTP_HX_TARGET="lab")
    assert part.lstrip().startswith('<div id="lab">') and "<html" not in part
    url = "/ru/lab/?exclude=haas&view=constructors"
    board = html(client, url, HTTP_HX_REQUEST="true", HTTP_HX_TARGET="standings")
    assert board.lstrip().startswith('<div id="standings">')


def test_lab_without_data(client):
    assert "Пробирки пустые" in html(client, "/ru/lab/")


def test_lab_share_picture(season, client):
    page = html(client, "/ru/lab/?exclude=mercedes")
    assert 'property="og:image" content="http://testserver/ru/lab/og.png?exclude=mercedes"' in page
    response = client.get("/ru/lab/og.png?exclude=mercedes")
    assert response["Content-Type"] == "image/png"
    assert Image.open(BytesIO(response.content)).size == (1200, 630)
    assert client.get("/ru/lab/og.png").status_code == 200


def test_lab_is_in_the_menu(season, client):
    assert 'href="/ru/lab/"' in html(client, "/ru/")


# ---------- dynamics ----------


def chart_data(page):
    return json.loads(page.split('id="dynamics-data" type="application/json">')[1].split("</script>")[0])


@pytest.mark.parametrize("url", ["/ru/standings/f1/", "/ru/standings/f15/", "/ru/lab/?exclude=haas&"])
def test_dynamics_tab_everywhere(season, client, url):
    sep = "" if url.endswith("&") else "?"
    page = html(client, f"{url}{sep}view=dynamics")
    assert "data-dynamics" in page and "vendor/d3/d3.min.js" in page
    data = chart_data(page)
    assert len(data["rounds"]) == 22 and data["rounds"][0]["code"] == "MEL"
    assert all(len(s["places"]) == 22 and len(s["totals"]) == 22 for s in data["drivers"])
    assert data["drivers"][0]["position"] == 1 and data["teams"]


def test_dynamics_matches_the_table(season):
    standings = standings_for(2026, ["mercedes"])
    data = f1x.dynamics(standings, 2026)
    leader = data["drivers"][0]
    assert leader["places"][-1] == 1 and leader["totals"][-1] == leader["points"]
    assert all(t["id"] != "mercedes" for t in data["teams"])
    # teammates share a colour: the second one is dashed
    by_team = {}
    for s in data["drivers"]:
        by_team.setdefault(s["color"], []).append(s["dashed"])
    assert any(flags[0] is False and True in flags[1:] for flags in by_team.values())


def test_dynamics_without_data(client):
    assert "Динамики пока нет" in html(client, "/ru/standings/f1/?view=dynamics")
