from django.conf import settings
from django.db import models
from django.utils.translation import gettext_lazy as _

from f1data.models import Driver, Race


class Prediction(models.Model):
    """One user's podium and F1.5 winner for one round. Editable until qualifying starts."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="predictions", verbose_name=_("кто")
    )
    race = models.ForeignKey(
        Race, on_delete=models.CASCADE, related_name="predictions", verbose_name=_("этап")
    )
    p1 = models.ForeignKey(Driver, on_delete=models.PROTECT, related_name="+", verbose_name="P1")
    p2 = models.ForeignKey(Driver, on_delete=models.PROTECT, related_name="+", verbose_name="P2")
    p3 = models.ForeignKey(Driver, on_delete=models.PROTECT, related_name="+", verbose_name="P3")
    f15 = models.ForeignKey(
        Driver, on_delete=models.PROTECT, related_name="+", verbose_name=_("победитель F1.5")
    )
    created_at = models.DateTimeField(_("создан"), auto_now_add=True)
    updated_at = models.DateTimeField(_("изменён"), auto_now=True)
    # filled in after the results are synced; None = not scored yet
    points = models.PositiveSmallIntegerField(_("очки"), null=True, blank=True)
    exact = models.PositiveSmallIntegerField(_("точных мест"), default=0)
    f15_hit = models.BooleanField(_("угадан победитель F1.5"), default=False)
    breakdown = models.JSONField(_("разбор"), default=dict, blank=True)
    scored_at = models.DateTimeField(_("посчитан"), null=True, blank=True)

    class Meta:
        ordering = ["race", "-points", "created_at"]
        constraints = [models.UniqueConstraint(fields=["user", "race"], name="prediction_one_per_round")]
        indexes = [models.Index(fields=["race", "points"])]
        verbose_name = _("прогноз")
        verbose_name_plural = _("прогнозы")

    def __str__(self):
        return f"{self.user} · {self.race}"

    @property
    def podium(self) -> list[Driver]:
        return [self.p1, self.p2, self.p3]

    @property
    def plates(self) -> list[dict]:
        """The four picks for templates; after scoring each carries the points it earned."""
        scored = self.points is not None
        marks = self.breakdown or {}
        found = [
            {"label": f"P{i}", "driver": d, "got": marks.get(f"p{i}", 0) if scored else None, "f15": False}
            for i, d in enumerate(self.podium, start=1)
        ]
        found.append(
            {"label": "F1.5", "driver": self.f15, "got": marks.get("f15", 0) if scored else None, "f15": True}
        )
        return found
