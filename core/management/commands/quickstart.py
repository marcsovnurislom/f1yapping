"""One command from a fresh clone to a working site: database, F1 data from the offline snapshot."""

import socket
import threading
import webbrowser

from django.conf import settings
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError

from f1data.models import Result

HOST = "127.0.0.1"


def free_port(start: int = 8000, tries: int = 20) -> int:
    """The first port from `start` that nobody listens on (8000 is often taken by another dev server)."""
    for port in range(start, start + tries):
        with socket.socket() as probe:
            probe.settimeout(0.2)
            if probe.connect_ex((HOST, port)) == 0:
                continue  # someone answers there
        with socket.socket() as probe:
            try:
                probe.bind((HOST, port))
            except OSError:
                continue
        return port
    raise CommandError(f"no free port in {start}-{start + tries - 1}")


class Command(BaseCommand):
    help = (
        "Prepare a fresh clone: create the database and load F1 data from fixtures/jolpica "
        "(no internet). With --serve, then run the site on the first free port from 8000."
    )

    def add_arguments(self, parser):
        parser.add_argument("--serve", action="store_true", help="run the site afterwards")
        parser.add_argument("--no-browser", action="store_true", help="with --serve: do not open a browser")

    def handle(self, *args, serve=False, no_browser=False, **options):
        self.stdout.write("1/2 database...")
        call_command("migrate", interactive=False, verbosity=0)
        self.stdout.write("2/2 F1 data from the offline snapshot...")
        snapshots = sorted((settings.BASE_DIR / "fixtures" / "jolpica").glob("[0-9][0-9][0-9][0-9]"))
        for folder in snapshots:
            year = int(folder.name)
            if Result.objects.filter(race__season_id=year).exists():
                self.stdout.write(f"    {year}: already loaded")
                continue
            call_command("sync_f1", str(year), from_snapshot=True, stdout=self.stdout)
        if "news" in settings.INSTALLED_APPS and settings.DEBUG:  # demo users and articles, local only
            call_command("seed_demo", stdout=self.stdout)
        if "predictions" in settings.INSTALLED_APPS and settings.DEBUG:
            call_command("seed_predictions", stdout=self.stdout)
        if not serve:
            self.stdout.write(self.style.SUCCESS("Ready. Run: python manage.py runserver"))
            return

        port = free_port()
        url = f"http://{HOST}:{port}/"
        self.stdout.write(self.style.SUCCESS(f"Ready. Site: {url}   (stop: Ctrl+C)"))
        if not no_browser:
            threading.Timer(1.5, webbrowser.open, [url]).start()
        # no autoreloader: it would restart this whole command in a child process
        call_command("runserver", f"{HOST}:{port}", use_reloader=False)
