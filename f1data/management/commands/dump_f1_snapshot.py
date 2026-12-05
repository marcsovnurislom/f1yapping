import shutil

from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from f1data import jolpica
from f1data.services import dump_snapshot


class Command(BaseCommand):
    help = "Save Jolpica's raw answers for a season to fixtures/jolpica/<season>/ (for offline demos)."

    def add_arguments(self, parser):
        parser.add_argument("season", nargs="?", type=int, help="Season year (default: the current year)")

    def handle(self, *args, season=None, **options):
        year = season or timezone.now().year
        target = jolpica.snapshot_dir(year)
        temp = target.with_name(f"{year}.partial")
        shutil.rmtree(temp, ignore_errors=True)
        fetcher = jolpica.HttpFetcher(record_to=temp)
        try:
            rounds = dump_snapshot(year, fetcher)
        except jolpica.JolpicaError as exc:
            shutil.rmtree(temp, ignore_errors=True)
            raise CommandError(f"snapshot not saved: {exc}") from exc
        # Swap only once everything arrived: a half-written snapshot never replaces a good one.
        shutil.rmtree(target, ignore_errors=True)
        temp.rename(target)
        files = len(list(target.glob("*.json")))
        self.stdout.write(
            f"{year}: {rounds} rounds in the calendar, {files} files, {fetcher.requests} requests -> {target}"
        )
