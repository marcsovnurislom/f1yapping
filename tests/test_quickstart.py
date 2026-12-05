"""The friends' one-step start: a fresh database gets the season from the files in the repo."""

import io
import socket

import pytest
from django.core.management import call_command

from core.management.commands import quickstart
from f1data.models import Race, Result


@pytest.mark.django_db
def test_quickstart_loads_the_snapshot_once():
    out = io.StringIO()
    call_command("quickstart", stdout=out)
    assert Race.objects.filter(season_id=2026).count() == 23
    loaded = Result.objects.count()
    assert loaded > 0
    call_command("quickstart", stdout=out)  # a second start does not load again
    assert Result.objects.count() == loaded
    assert "2026: already loaded" in out.getvalue()


def test_free_port_skips_a_busy_one():
    with socket.socket() as busy:
        busy.bind((quickstart.HOST, 0))
        busy.listen()
        taken = busy.getsockname()[1]
        assert quickstart.free_port(taken, tries=5) != taken


def test_free_port_gives_up():
    with socket.socket() as busy:
        busy.bind((quickstart.HOST, 0))
        busy.listen()
        with pytest.raises(quickstart.CommandError):
            quickstart.free_port(busy.getsockname()[1], tries=1)


@pytest.mark.django_db
def test_serve_runs_the_site_on_a_free_port(monkeypatch):
    calls = []
    monkeypatch.setattr(quickstart, "free_port", lambda: 8123)
    monkeypatch.setattr(quickstart.threading, "Timer", lambda *a: type("T", (), {"start": lambda s: None})())
    real = quickstart.call_command

    def fake(name, *args, **kwargs):
        if name == "runserver":
            calls.append((args, kwargs))
            return None
        return real(name, *args, **kwargs)

    monkeypatch.setattr(quickstart, "call_command", fake)
    out = io.StringIO()
    call_command("quickstart", serve=True, stdout=out)
    assert calls == [(("127.0.0.1:8123",), {"use_reloader": False})]
    assert "http://127.0.0.1:8123/" in out.getvalue()
