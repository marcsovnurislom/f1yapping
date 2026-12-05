import time

from django.core.management import call_command
from django.core.management.base import BaseCommand
from django.utils import timezone

from f1data.services import next_sync_delay


class Command(BaseCommand):
    help = (
        "Local sync worker: runs sync_f1 every 15 minutes during a race weekend, every 6 hours otherwise. "
        "In production a GitHub Actions cron runs sync_f1 instead."
    )

    def add_arguments(self, parser):
        parser.add_argument("--once", action="store_true", help="Run one sync and exit")

    def handle(self, *args, once=False, **options):
        while True:
            try:
                call_command("sync_f1", stdout=self.stdout, stderr=self.stderr)
            except Exception as exc:  # keep the worker alive; the SyncLog has the details
                self.stderr.write(f"sync failed: {exc}")
            if once:
                return
            delay = next_sync_delay()
            self.stdout.write(f"next sync at {timezone.now() + delay:%Y-%m-%d %H:%M} UTC")
            time.sleep(delay.total_seconds())
