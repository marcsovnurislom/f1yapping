"""Demo predictions for a local run: the demo users "predicted" the last finished rounds,
then the real results scored them, so the tables are not empty. DEBUG only, unless --force.

The picks are made up (the podium from each race's top six, the F1.5 winner from the
first four outside the top teams, seeded per user and round) and written
straight to the database: the deadline is long gone for those rounds.
"""

import random

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

from f1data.models import Race, Result
from f1data.selectors import current_season
from predictions import services
from predictions.models import Prediction

DEMO_USERS = ("reader", "author", "admin")
ROUNDS = 4


class Command(BaseCommand):
    help = "Demo predictions of the demo users for the last finished rounds. DEBUG only, unless --force."

    def add_arguments(self, parser):
        parser.add_argument("--force", action="store_true", help="run even with DEBUG=False")

    def handle(self, *args, force=False, **options):
        if not settings.DEBUG and not force:
            raise CommandError(
                "seed_predictions is for local runs (DEBUG=True). Use --force if you really mean it."
            )
        season = current_season()
        users = list(get_user_model().objects.filter(username__in=DEMO_USERS))
        if not season or not users:
            self.stdout.write("    demo predictions: no season or no demo users, skipped")
            return
        races = list(
            Race.objects.filter(season_id=season, results__kind=Result.Kind.RACE)
            .distinct()
            .order_by("-round")[:ROUNDS]
        )
        made = 0
        for race in races:
            field = list(
                Result.objects.filter(race=race, kind=Result.Kind.RACE)
                .select_related("driver", "team")
                .order_by("position")
            )
            top = field[:6]
            out = set(services.f15_out(race))
            f15_field = [r for r in field if r.team.api_id not in out][:4]
            for user in users:
                if Prediction.objects.filter(user=user, race=race).exists():
                    continue
                rng = random.Random(f"{user.username}:{race.season_id}:{race.round}")
                podium = rng.sample(top, 3)
                f15 = rng.choice(f15_field or top)
                Prediction.objects.create(
                    user=user,
                    race=race,
                    p1=podium[0].driver,
                    p2=podium[1].driver,
                    p3=podium[2].driver,
                    f15=f15.driver,
                )
                made += 1
            services.score_race(race)
        self.stdout.write(f"    demo predictions: {made}")
