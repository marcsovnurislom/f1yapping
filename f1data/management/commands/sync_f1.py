from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from f1data import jolpica
from f1data.models import Race, SyncLog
from f1data.services import sync_season


class Command(BaseCommand):
    help = "Bring F1 data up to date from Jolpica (or from the offline snapshot)."

    def add_arguments(self, parser):
        parser.add_argument("season", nargs="?", type=int, help="Season year (default: the current year)")
        parser.add_argument(
            "--full", action="store_true", help="Re-read the whole season, not only new rounds"
        )
        parser.add_argument(
            "--from-snapshot", action="store_true", help="Read fixtures/jolpica/<season>/ instead of the API"
        )
        parser.add_argument("--max-requests", type=int, default=200, help="Stop after this many API requests")

    def handle(self, *args, season=None, full=False, from_snapshot=False, max_requests=200, **options):
        year = season or timezone.now().year
        if from_snapshot:
            try:
                fetcher = jolpica.SnapshotFetcher(year)
            except jolpica.JolpicaError as exc:
                raise CommandError(str(exc)) from exc
            full = True
        else:
            fetcher = jolpica.HttpFetcher(max_requests=max_requests)
            # The very first load of a season has nothing to be incremental against.
            full = full or not Race.objects.filter(season_id=year, results__isnull=False).exists()

        entry = sync_season(year, fetcher, full=full)
        created = sum(entry.stats.get("created", {}).values())
        updated = sum(entry.stats.get("updated", {}).values())
        deleted = sum(entry.stats.get("deleted", {}).values())
        rounds = ",".join(map(str, entry.rounds)) or "none"
        self.stdout.write(
            f"{year} {entry.source} {entry.mode}: {entry.status} | requests {entry.requests} | "
            f"rounds {rounds} | created {created}, updated {updated}, deleted {deleted}"
        )
        if entry.errors:
            self.stderr.write(entry.errors)
        if entry.status == SyncLog.Status.FAILED:
            raise CommandError("sync failed, see the SyncLog in the admin")
