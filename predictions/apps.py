from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _


class PredictionsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "predictions"
    verbose_name = _("Прогнозы")

    def ready(self):
        from f1data.signals import season_synced

        from .signals import score_after_sync

        season_synced.connect(score_after_sync, dispatch_uid="predictions-score-after-sync")
