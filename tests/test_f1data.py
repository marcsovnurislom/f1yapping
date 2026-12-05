import io
import json
import urllib.error
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from django.core.management import CommandError, call_command

from f1data import jolpica
from f1data.models import (
    F15Settings,
    OfficialConstructorStanding,
    OfficialDriverStanding,
    PointsSystem,
    QualifyingResult,
    Race,
    Result,
    Session,
    SyncLog,
    Team,
)
from f1data.services import next_sync_delay, parse_moment, rounds_to_refresh, sync_season

pytestmark = pytest.mark.django_db
SEASON = 2026
SNAPSHOT = jolpica.snapshot_dir(SEASON)  # fixed now: some tests point snapshot_dir elsewhere


# ---------- the HTTP client keeps to Jolpica's rules ----------


class FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def page(total, offset, races, limit=100):
    return {
        "MRData": {
            "limit": str(limit),
            "offset": str(offset),
            "total": str(total),
            "RaceTable": {"Races": races},
        }
    }


def make_fetcher(answers, **kwargs):
    """answers: list of dicts (JSON) or ints (HTTP error codes), served in order."""
    calls, sleeps = [], []

    def opener(request, timeout):
        calls.append(request)
        answer = answers.pop(0)
        if isinstance(answer, int):
            raise urllib.error.HTTPError(request.full_url, answer, "err", {}, None)
        return FakeResponse(json.dumps(answer).encode())

    fetcher = jolpica.HttpFetcher(opener=opener, sleep=sleeps.append, clock=lambda: 0.0, **kwargs)
    return fetcher, calls, sleeps


def test_client_sends_user_agent_and_page_size():
    fetcher, calls, _ = make_fetcher([page(0, 0, [])])
    fetcher.get("2026/results")
    assert calls[0].full_url.endswith("/2026/results.json?limit=100&offset=0")
    assert "F1Yapping" in calls[0].headers["User-agent"]


def test_client_waits_between_requests():
    fetcher, _, sleeps = make_fetcher([page(0, 0, []), page(0, 0, [])], min_interval=0.3)
    fetcher.get("2026")
    fetcher.get("2026")
    assert sleeps == [0.3]  # the fake clock never moves, so the second call waits the whole interval


def test_client_retries_429_and_5xx_with_backoff():
    fetcher, calls, sleeps = make_fetcher([429, 503, page(0, 0, [])], min_interval=0, backoff=1)
    assert fetcher.get("2026")["MRData"]["total"] == "0"
    assert len(calls) == 3
    assert sleeps == [1, 2]


def test_client_gives_up_after_retries_and_on_404():
    fetcher, _, _ = make_fetcher([500, 500, 500], min_interval=0, retries=2)
    with pytest.raises(jolpica.JolpicaError, match="HTTP 500"):
        fetcher.get("2026")
    fetcher, calls, _ = make_fetcher([404], min_interval=0)
    with pytest.raises(jolpica.JolpicaError, match="HTTP 404"):
        fetcher.get("2026")
    assert len(calls) == 1  # 404 is not worth retrying


def test_client_stops_at_request_budget():
    fetcher, _, _ = make_fetcher([page(0, 0, [])] * 3, min_interval=0, max_requests=2)
    fetcher.get("2026")
    fetcher.get("2026")
    with pytest.raises(jolpica.BudgetExceeded):
        fetcher.get("2026")


def test_pages_merge_a_race_split_across_pages():
    first = page(3, 0, [{"round": "1", "Results": [{"p": 1}, {"p": 2}]}], limit=2)
    second = page(3, 2, [{"round": "1", "Results": [{"p": 3}]}], limit=2)
    fetcher, calls, _ = make_fetcher([first, second], min_interval=0)
    merged = jolpica.races(fetcher, "2026/results", "Results")
    assert [r["p"] for r in merged[0]["Results"]] == [1, 2, 3]
    assert calls[1].full_url.endswith("offset=2")


def test_recording_writes_snapshot_files(tmp_path):
    fetcher, _, _ = make_fetcher([page(0, 0, [])], record_to=tmp_path)
    fetcher.get("2026/7/driverStandings")
    assert (tmp_path / "7__driverStandings.json").exists()
    assert jolpica.snapshot_name("2026", 0) == "season.json"
    assert jolpica.snapshot_name("2026/results", 100) == "results__offset-100.json"


def test_missing_snapshot_is_a_clear_error(tmp_path):
    with pytest.raises(jolpica.JolpicaError, match="dump_f1_snapshot"):
        jolpica.SnapshotFetcher(1950, tmp_path / "nope")


def test_parse_moment():
    assert parse_moment("2026-03-08", "04:00:00Z") == (datetime(2026, 3, 8, 4, tzinfo=UTC), True)
    assert parse_moment("1950-05-13", None) == (datetime(1950, 5, 13, tzinfo=UTC), False)


# ---------- sync from the real 2026 snapshot ----------


@pytest.fixture
def synced():
    return sync_season(SEASON, jolpica.SnapshotFetcher(SEASON), full=True)


def test_snapshot_sync_loads_the_season(synced):
    assert synced.status == SyncLog.Status.OK
    assert Race.objects.filter(season=SEASON).count() == 23
    assert Team.objects.count() == 11
    assert Result.objects.filter(kind=Result.Kind.RACE).count() == 484
    assert Result.objects.filter(kind=Result.Kind.SPRINT).count() == 132
    assert QualifyingResult.objects.count() == 479
    assert synced.rounds == list(range(1, 23))
    assert Race.objects.get(season=SEASON, round=1).sessions.count() == 5  # FP1-3, quali, race
    assert Race.objects.get(season=SEASON, round=2).sessions.filter(kind=Session.Kind.SPRINT).exists()


def test_second_sync_changes_nothing(synced):
    counts = (Result.objects.count(), OfficialDriverStanding.objects.count(), Session.objects.count())
    again = sync_season(SEASON, jolpica.SnapshotFetcher(SEASON), full=True)
    assert again.stats == {"created": {}, "updated": {}, "deleted": {}}
    assert (Result.objects.count(), OfficialDriverStanding.objects.count(), Session.objects.count()) == counts


def test_official_points_add_up(synced):
    """The stored standings after the last round equal the sum of stored race + sprint points."""
    last = Race.objects.get(season=SEASON, round=22)
    for standing in OfficialDriverStanding.objects.filter(race=last).select_related("driver"):
        total = sum(r.points for r in Result.objects.filter(race__season=SEASON, driver=standing.driver))
        assert total == standing.points, standing.driver
    teams = OfficialConstructorStanding.objects.filter(race=last).order_by("position")
    assert teams.first().team.api_id == "mercedes"


def test_admin_colour_survives_a_sync(synced):
    Team.objects.filter(api_id="ferrari").update(color="#123456", short_name="Скудерия")
    sync_season(SEASON, jolpica.SnapshotFetcher(SEASON), full=True)
    ferrari = Team.objects.get(api_id="ferrari")
    assert (ferrari.color, ferrari.short_name) == ("#123456", "Скудерия")


def test_new_team_gets_default_colour(synced):
    assert Team.objects.get(api_id="mclaren").color == "#FF8000"


def test_changed_result_is_updated_and_vanished_row_removed(synced):
    row = Result.objects.filter(race__round=1, kind="race").first()
    row.points = Decimal("99")
    row.save()
    first = Result.objects.filter(race__round=1, kind="race")
    stray = Result.objects.filter(kind="race").exclude(driver__in=first.values("driver")).first()
    stray.pk, stray.race = None, row.race  # a driver Jolpica does not list in round 1
    stray.save()
    log = sync_season(SEASON, jolpica.SnapshotFetcher(SEASON), full=True)
    row.refresh_from_db()
    assert row.points != Decimal("99")
    assert log.stats["updated"] == {"Result": 1}
    assert log.stats["deleted"] == {"Result": 1}
    assert not Result.objects.filter(race=row.race, kind="race", driver=stray.driver).exists()


def test_incremental_plan(synced):
    races = {r.round: r for r in Race.objects.filter(season=SEASON)}
    last = races[22].race_start
    # A week after round 22: nothing to re-read; round 23 has not started.
    assert rounds_to_refresh(races, last + timedelta(days=5)) == ([], [])
    # A day after round 22: re-read it (penalties).
    assert rounds_to_refresh(races, last + timedelta(days=1)) == ([22], [])
    # After qualifying of round 23 but before its race: qualifying only.
    quali = races[23].sessions.get(kind=Session.Kind.QUALIFYING).start
    assert rounds_to_refresh(races, quali + timedelta(hours=2)) == ([], [23])
    # After the race of round 23, which has no results stored yet.
    assert rounds_to_refresh(races, races[23].race_start + timedelta(hours=3)) == ([23], [])


def test_incremental_sync_reads_only_the_recent_round(synced):
    races = {r.round: r for r in Race.objects.filter(season=SEASON)}
    snapshot = jolpica.SnapshotFetcher(SEASON)
    keys = {"results": "Results", "sprint": "SprintResults", "qualifying": "QualifyingResults"}
    one_round = {
        f"{SEASON}/22/{kind}": [
            r for r in jolpica.races(snapshot, f"{SEASON}/{kind}", key) if r["round"] == "22"
        ]
        for kind, key in keys.items()
    }
    asked = []

    class OneRoundApi:
        source = "api"
        requests = 0

        def get(self, path, offset=0):
            asked.append(path)
            if path in one_round:
                return page(len(one_round[path]), 0, one_round[path])
            return snapshot.get(path, offset)

    log = sync_season(SEASON, OneRoundApi(), now=races[22].race_start + timedelta(hours=5))
    assert log.status == SyncLog.Status.OK
    assert log.rounds == [22]
    assert log.stats == {"created": {}, "updated": {}, "deleted": {}}
    assert set(asked) <= {
        str(SEASON),
        *one_round,
        f"{SEASON}/22/driverStandings",
        f"{SEASON}/22/constructorStandings",
    }
    assert f"{SEASON}/22/driverStandings" in asked


def test_failed_fetch_is_logged():
    class Broken:
        source = "api"
        requests = 0

        def get(self, path, offset=0):
            raise jolpica.JolpicaError("down")

    log = sync_season(SEASON, Broken())
    assert log.status == SyncLog.Status.FAILED
    assert "down" in log.errors


def test_sync_command_from_snapshot():
    out = io.StringIO()
    call_command("sync_f1", str(SEASON), "--from-snapshot", stdout=out)
    assert "snapshot full: ok" in out.getvalue()


def test_next_sync_delay(synced):
    race = Race.objects.get(season=SEASON, round=23)
    fp1 = race.sessions.get(kind=Session.Kind.FP1).start
    assert next_sync_delay(fp1 + timedelta(minutes=1)) == timedelta(minutes=15)
    assert next_sync_delay(race.race_start + timedelta(hours=5)) == timedelta(minutes=15)
    assert next_sync_delay(race.race_start + timedelta(hours=7)) == timedelta(hours=6)
    assert next_sync_delay(fp1 - timedelta(days=3)) == timedelta(hours=6)


def test_points_system_is_data():
    system = PointsSystem.for_season(2026)
    assert system.race[:3] == [25, 18, 15] and len(system.race) == 10
    assert system.sprint == [8, 7, 6, 5, 4, 3, 2, 1]
    assert system.points_for(Result.Kind.SPRINT, 8) == 1
    assert system.points_for(Result.Kind.RACE, 11) == 0


def test_f15_settings_is_a_singleton():
    a = F15Settings.load()
    b = F15Settings.load()
    assert a.pk == b.pk == 1
    assert a.mode == F15Settings.Mode.AUTO


# ---------- commands and admin ----------


class SnapshotAsApi(jolpica.SnapshotFetcher):
    """Stands in for HttpFetcher in command tests: serves the real snapshot, records like the API."""

    source = "api"

    def __init__(self, record_to=None, **kwargs):
        super().__init__(SEASON, SNAPSHOT)
        self.record_to = record_to

    def get(self, path, offset=0):
        data = super().get(path, offset)
        self.requests += 1
        if self.record_to is not None:
            self.record_to.mkdir(parents=True, exist_ok=True)
            (self.record_to / jolpica.snapshot_name(path, offset)).write_text(
                json.dumps(data), encoding="utf-8"
            )
        return data


def test_dump_snapshot_command(tmp_path, monkeypatch):
    from f1data.management.commands import dump_f1_snapshot

    real = SNAPSHOT
    monkeypatch.setattr(dump_f1_snapshot.jolpica, "HttpFetcher", SnapshotAsApi)
    monkeypatch.setattr(dump_f1_snapshot.jolpica, "snapshot_dir", lambda year: tmp_path / str(year))
    out = io.StringIO()
    call_command("dump_f1_snapshot", str(SEASON), stdout=out)
    saved = sorted(p.name for p in (tmp_path / str(SEASON)).iterdir())
    assert saved == sorted(p.name for p in real.iterdir())
    assert not (tmp_path / f"{SEASON}.partial").exists()
    assert "23 rounds" in out.getvalue()


def test_dump_failure_keeps_the_old_snapshot(tmp_path, monkeypatch):
    from f1data.management.commands import dump_f1_snapshot

    class Down:
        def __init__(self, **kwargs):
            self.requests = 0

        def get(self, path, offset=0):
            raise jolpica.JolpicaError("down")

    old = tmp_path / str(SEASON)
    old.mkdir()
    (old / "season.json").write_text("{}")
    monkeypatch.setattr(dump_f1_snapshot.jolpica, "HttpFetcher", Down)
    monkeypatch.setattr(dump_f1_snapshot.jolpica, "snapshot_dir", lambda year: tmp_path / str(year))
    with pytest.raises(CommandError, match="not saved"):
        call_command("dump_f1_snapshot", str(SEASON))
    assert (old / "season.json").exists()


def test_sync_command_api_first_run_is_full_then_scheduler(monkeypatch):
    from f1data.management.commands import sync_f1

    monkeypatch.setattr(sync_f1.jolpica, "HttpFetcher", SnapshotAsApi)
    out = io.StringIO()
    call_command("run_scheduler", "--once", stdout=out)
    assert "api full: ok" in out.getvalue()


def test_sync_command_errors(monkeypatch, tmp_path):
    from f1data.management.commands import sync_f1

    monkeypatch.setattr(sync_f1.jolpica, "snapshot_dir", lambda year: tmp_path / "none")
    with pytest.raises(CommandError, match="no snapshot"):
        call_command("sync_f1", "1999", "--from-snapshot")

    class Down(SnapshotAsApi):
        def get(self, path, offset=0):
            raise jolpica.JolpicaError("down")

    monkeypatch.setattr(sync_f1.jolpica, "HttpFetcher", Down)
    with pytest.raises(CommandError, match="sync failed"):
        call_command("sync_f1", str(SEASON), stderr=io.StringIO())


def test_admin_pages_open(synced, admin_client):
    for name in [
        "team",
        "driver",
        "circuit",
        "race",
        "result",
        "qualifyingresult",
        "officialdriverstanding",
        "officialconstructorstanding",
        "season",
        "pointssystem",
        "synclog",
        "f15settings",
    ]:
        response = admin_client.get(f"/ru/admin/f1data/{name}/")
        assert response.status_code == 200, name
    assert b"#FF8000" in admin_client.get("/ru/admin/f1data/team/").content
    race = Race.objects.get(season=SEASON, round=1)
    assert admin_client.get(f"/ru/admin/f1data/race/{race.pk}/change/").status_code == 200
