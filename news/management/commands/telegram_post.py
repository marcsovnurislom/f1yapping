from django.core.management.base import BaseCommand

from news import telegram


class Command(BaseCommand):
    help = "Send queued articles to the Telegram channel (no-op unless TELEGRAM_* are set)."

    def handle(self, *args, **options):
        sent, failed = telegram.send_pending()
        if sent or failed:
            self.stdout.write(f"telegram: sent {sent}, failed {failed}")
