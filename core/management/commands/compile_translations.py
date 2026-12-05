"""Compile locale/*/LC_MESSAGES/*.po into .mo with polib.

Django's own `compilemessages` needs GNU gettext (msgfmt), which is usually missing
on Windows. This command does the same job in pure Python, so it works everywhere.
"""

from pathlib import Path

import polib
from django.conf import settings
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Compile .po translation files to .mo without GNU gettext."

    def handle(self, *args, **options):
        count = 0
        for locale_dir in settings.LOCALE_PATHS:
            for po_path in Path(locale_dir).glob("*/LC_MESSAGES/*.po"):
                po = polib.pofile(str(po_path))
                po.save_as_mofile(str(po_path.with_suffix(".mo")))
                count += 1
                self.stdout.write(f"{po_path} ({po.percent_translated()}% translated)")
        self.stdout.write(self.style.SUCCESS(f"Compiled {count} file(s)."))
