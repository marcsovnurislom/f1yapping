import time

from django.core.management import call_command
from django.core.management.base import BaseCommand
from django.utils import timezone

from f1data.services import next_sync_delay

TICK_SECONDS = 60  # scheduled articles go out within a minute


class Command(BaseCommand):
    help = (
        "Local worker: publishes scheduled articles every minute and runs sync_f1 every 15 minutes "
        "during a race weekend, every 6 hours otherwise. In production a GitHub Actions cron runs "
        "sync_f1 and publish_scheduled instead."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--once", action="store_true", help="Run one sync and one publish pass, then exit"
        )

    def handle(self, *args, once=False, **options):
        next_sync = timezone.now()
        while True:
            try:
                call_command("publish_scheduled", stdout=self.stdout)
            except Exception as exc:  # keep the worker alive
                self.stderr.write(f"publish failed: {exc}")
            try:
                call_command("telegram_post", stdout=self.stdout)
            except Exception as exc:  # keep the worker alive
                self.stderr.write(f"telegram failed: {exc}")
            if timezone.now() >= next_sync:
                try:
                    call_command("sync_f1", stdout=self.stdout, stderr=self.stderr)
                except Exception as exc:  # keep the worker alive; the SyncLog has the details
                    self.stderr.write(f"sync failed: {exc}")
                next_sync = timezone.now() + next_sync_delay()
                self.stdout.write(f"next sync at {next_sync:%Y-%m-%d %H:%M} UTC")
            if once:
                return
            time.sleep(TICK_SECONDS)
