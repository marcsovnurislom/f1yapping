from django.core.management.base import BaseCommand

from news.services import publish_due


class Command(BaseCommand):
    help = "Publish scheduled articles whose time has come (run_scheduler does this every minute)."

    def handle(self, *args, **options):
        published = publish_due()
        if published or options["verbosity"] > 1:
            self.stdout.write(f"published: {published}")
