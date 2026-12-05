"""Formula 1 data, mirrored from Jolpica by the sync worker (see services.py).

Entities are keyed by Jolpica's own ids (driverId, constructorId, circuitId), never by names:
names change every few seasons, ids do not. The site only ever reads these tables; it never
calls the API while serving a request.
"""

from django.core.validators import RegexValidator
from django.db import models
from django.utils.translation import gettext_lazy as _

hex_color = RegexValidator(r"^#[0-9A-Fa-f]{6}$", _("Цвет в формате #RRGGBB"))


class PointsSystem(models.Model):
    """Points per finishing place, stored as data so a rule change is a new row, not a code change."""

    name = models.CharField(_("название"), max_length=60, unique=True)
    valid_from = models.PositiveSmallIntegerField(_("действует с сезона"), unique=True)
    race = models.JSONField(_("очки за гонку"), help_text=_("Список очков за 1-е, 2-е, … место"))
    sprint = models.JSONField(_("очки за спринт"), default=list, blank=True)

    class Meta:
        ordering = ["-valid_from"]
        verbose_name = _("система очков")
        verbose_name_plural = _("системы очков")

    def __str__(self):
        return self.name

    def points_for(self, kind: str, place: int) -> int:
        table = self.sprint if kind == Result.Kind.SPRINT else self.race
        return table[place - 1] if 1 <= place <= len(table) else 0

    @classmethod
    def for_season(cls, year: int) -> "PointsSystem | None":
        return cls.objects.filter(valid_from__lte=year).order_by("-valid_from").first()


class Season(models.Model):
    year = models.PositiveSmallIntegerField(_("сезон"), primary_key=True)
    points_system = models.ForeignKey(
        PointsSystem, on_delete=models.PROTECT, null=True, blank=True, verbose_name=_("система очков")
    )
    rounds = models.PositiveSmallIntegerField(_("этапов в календаре"), default=0)

    class Meta:
        ordering = ["-year"]
        verbose_name = _("сезон")
        verbose_name_plural = _("сезоны")

    def __str__(self):
        return str(self.year)


class Team(models.Model):
    api_id = models.CharField("constructorId", max_length=64, unique=True)
    name = models.CharField(_("название"), max_length=100)
    short_name = models.CharField(
        _("короткое название"), max_length=30, blank=True, help_text=_("Для таблиц и чипов")
    )
    color = models.CharField(_("цвет"), max_length=7, default="#888888", validators=[hex_color])
    nationality = models.CharField(_("страна"), max_length=60, blank=True)
    url = models.URLField(blank=True)

    class Meta:
        ordering = ["name"]
        verbose_name = _("команда")
        verbose_name_plural = _("команды")

    def __str__(self):
        return self.name

    @property
    def display_name(self) -> str:
        return self.short_name or self.name


class Driver(models.Model):
    api_id = models.CharField("driverId", max_length=64, unique=True)
    code = models.CharField(_("код"), max_length=3, blank=True)
    number = models.PositiveSmallIntegerField(_("номер"), null=True, blank=True)
    given_name = models.CharField(_("имя"), max_length=60)
    family_name = models.CharField(_("фамилия"), max_length=60)
    date_of_birth = models.DateField(_("дата рождения"), null=True, blank=True)
    nationality = models.CharField(_("национальность"), max_length=60, blank=True)
    url = models.URLField(blank=True)

    class Meta:
        ordering = ["family_name", "given_name"]
        verbose_name = _("пилот")
        verbose_name_plural = _("пилоты")

    def __str__(self):
        return self.full_name

    @property
    def full_name(self) -> str:
        return f"{self.given_name} {self.family_name}"


class Circuit(models.Model):
    api_id = models.CharField("circuitId", max_length=64, unique=True)
    name = models.CharField(_("название"), max_length=120)
    locality = models.CharField(_("город"), max_length=80, blank=True)
    country = models.CharField(_("страна"), max_length=80, blank=True)
    lat = models.FloatField(null=True, blank=True)
    lng = models.FloatField(null=True, blank=True)
    url = models.URLField(blank=True)

    class Meta:
        ordering = ["name"]
        verbose_name = _("трасса")
        verbose_name_plural = _("трассы")

    def __str__(self):
        return self.name


class Race(models.Model):
    """One round of a season (a Grand Prix weekend)."""

    season = models.ForeignKey(
        Season, on_delete=models.CASCADE, related_name="races", verbose_name=_("сезон")
    )
    round = models.PositiveSmallIntegerField(_("этап"))
    name = models.CharField(_("название"), max_length=120)
    circuit = models.ForeignKey(
        Circuit, on_delete=models.PROTECT, related_name="races", verbose_name=_("трасса")
    )
    race_start = models.DateTimeField(_("старт гонки (UTC)"))
    time_known = models.BooleanField(_("время известно"), default=True)
    url = models.URLField(blank=True)

    class Meta:
        ordering = ["season", "round"]
        constraints = [models.UniqueConstraint(fields=["season", "round"], name="race_unique_round")]
        verbose_name = _("этап")
        verbose_name_plural = _("этапы")

    def __str__(self):
        return f"{self.season_id} · {self.round}. {self.name}"


class Session(models.Model):
    class Kind(models.TextChoices):
        FP1 = "fp1", _("Практика 1")
        FP2 = "fp2", _("Практика 2")
        FP3 = "fp3", _("Практика 3")
        SPRINT_QUALIFYING = "sprint_quali", _("Квалификация спринта")
        SPRINT = "sprint", _("Спринт")
        QUALIFYING = "quali", _("Квалификация")
        RACE = "race", _("Гонка")

    race = models.ForeignKey(Race, on_delete=models.CASCADE, related_name="sessions", verbose_name=_("этап"))
    kind = models.CharField(_("сессия"), max_length=12, choices=Kind.choices)
    start = models.DateTimeField(_("начало (UTC)"))
    time_known = models.BooleanField(_("время известно"), default=True)

    class Meta:
        ordering = ["start"]
        constraints = [models.UniqueConstraint(fields=["race", "kind"], name="session_unique_kind")]
        verbose_name = _("сессия")
        verbose_name_plural = _("сессии")

    def __str__(self):
        return f"{self.race} · {self.get_kind_display()}"


class Result(models.Model):
    """A classified (or not) finisher of a race or a sprint.

    `team` is the team in THIS result, so mid-season driver moves are counted correctly.
    `position` is the order of the official result (Jolpica orders retirements too);
    `position_text` tells whether that place was classified: a number, or R/D/E/W/F/N.
    """

    class Kind(models.TextChoices):
        RACE = "race", _("Гонка")
        SPRINT = "sprint", _("Спринт")

    race = models.ForeignKey(Race, on_delete=models.CASCADE, related_name="results", verbose_name=_("этап"))
    kind = models.CharField(_("тип"), max_length=6, choices=Kind.choices)
    driver = models.ForeignKey(
        Driver, on_delete=models.PROTECT, related_name="results", verbose_name=_("пилот")
    )
    team = models.ForeignKey(
        Team, on_delete=models.PROTECT, related_name="results", verbose_name=_("команда")
    )
    number = models.PositiveSmallIntegerField(_("номер машины"), null=True, blank=True)
    grid = models.PositiveSmallIntegerField(_("старт"), null=True, blank=True)
    position = models.PositiveSmallIntegerField(_("место"))
    position_text = models.CharField(_("место (текст)"), max_length=4)
    status = models.CharField(_("статус"), max_length=60, blank=True)
    points = models.DecimalField(_("очки"), max_digits=5, decimal_places=1, default=0)
    laps = models.PositiveSmallIntegerField(_("круги"), default=0)
    time = models.CharField(_("время"), max_length=20, blank=True)
    millis = models.PositiveBigIntegerField(null=True, blank=True)

    class Meta:
        ordering = ["race", "kind", "position"]
        constraints = [
            models.UniqueConstraint(fields=["race", "kind", "driver"], name="result_unique_driver")
        ]
        verbose_name = _("результат")
        verbose_name_plural = _("результаты")

    def __str__(self):
        return f"{self.race} · {self.kind} · {self.position_text} {self.driver}"

    @property
    def classified(self) -> bool:
        return self.position_text.isdigit()


class QualifyingResult(models.Model):
    race = models.ForeignKey(
        Race, on_delete=models.CASCADE, related_name="qualifying", verbose_name=_("этап")
    )
    driver = models.ForeignKey(Driver, on_delete=models.PROTECT, related_name="+", verbose_name=_("пилот"))
    team = models.ForeignKey(Team, on_delete=models.PROTECT, related_name="+", verbose_name=_("команда"))
    position = models.PositiveSmallIntegerField(_("место"))
    q1 = models.CharField("Q1", max_length=12, blank=True)
    q2 = models.CharField("Q2", max_length=12, blank=True)
    q3 = models.CharField("Q3", max_length=12, blank=True)

    class Meta:
        ordering = ["race", "position"]
        constraints = [models.UniqueConstraint(fields=["race", "driver"], name="quali_unique_driver")]
        verbose_name = _("результат квалификации")
        verbose_name_plural = _("результаты квалификации")

    def __str__(self):
        return f"{self.race} · Q{self.position} {self.driver}"


class OfficialDriverStanding(models.Model):
    """The official championship table right after a round, exactly as Jolpica publishes it."""

    race = models.ForeignKey(Race, on_delete=models.CASCADE, related_name="driver_standings")
    driver = models.ForeignKey(Driver, on_delete=models.PROTECT, related_name="+", verbose_name=_("пилот"))
    team = models.ForeignKey(
        Team, on_delete=models.PROTECT, related_name="+", null=True, verbose_name=_("команда (последняя)")
    )
    position = models.PositiveSmallIntegerField(_("место"), null=True)
    position_text = models.CharField(_("место (текст)"), max_length=4)
    points = models.DecimalField(_("очки"), max_digits=6, decimal_places=1)
    wins = models.PositiveSmallIntegerField(_("победы"), default=0)

    class Meta:
        ordering = ["race", "position"]
        constraints = [models.UniqueConstraint(fields=["race", "driver"], name="dstanding_unique_driver")]
        verbose_name = _("официальная таблица пилотов")
        verbose_name_plural = _("официальные таблицы пилотов")

    def __str__(self):
        return f"{self.race} · {self.position_text}. {self.driver} {self.points}"


class OfficialConstructorStanding(models.Model):
    race = models.ForeignKey(Race, on_delete=models.CASCADE, related_name="constructor_standings")
    team = models.ForeignKey(Team, on_delete=models.PROTECT, related_name="+", verbose_name=_("команда"))
    position = models.PositiveSmallIntegerField(_("место"), null=True)
    position_text = models.CharField(_("место (текст)"), max_length=4)
    points = models.DecimalField(_("очки"), max_digits=6, decimal_places=1)
    wins = models.PositiveSmallIntegerField(_("победы"), default=0)

    class Meta:
        ordering = ["race", "position"]
        constraints = [models.UniqueConstraint(fields=["race", "team"], name="cstanding_unique_team")]
        verbose_name = _("официальный кубок конструкторов")
        verbose_name_plural = _("официальный кубок конструкторов")

    def __str__(self):
        return f"{self.race} · {self.position_text}. {self.team} {self.points}"


class SyncLog(models.Model):
    class Status(models.TextChoices):
        RUNNING = "running", _("идёт")
        OK = "ok", _("успех")
        PARTIAL = "partial", _("с ошибками")
        FAILED = "failed", _("провал")

    started_at = models.DateTimeField(_("начало"), auto_now_add=True)
    finished_at = models.DateTimeField(_("конец"), null=True, blank=True)
    season = models.PositiveSmallIntegerField(_("сезон"))
    source = models.CharField(_("источник"), max_length=10)  # "api" | "snapshot"
    mode = models.CharField(_("режим"), max_length=12)  # "full" | "incremental"
    status = models.CharField(_("статус"), max_length=8, choices=Status.choices, default=Status.RUNNING)
    requests = models.PositiveIntegerField(_("запросов к API"), default=0)
    rounds = models.JSONField(_("обновлённые этапы"), default=list, blank=True)
    stats = models.JSONField(_("создано / обновлено"), default=dict, blank=True)
    errors = models.TextField(_("ошибки"), blank=True)

    class Meta:
        ordering = ["-started_at"]
        get_latest_by = "started_at"
        verbose_name = _("запуск синхронизации")
        verbose_name_plural = _("журнал синхронизации")

    def __str__(self):
        return f"{self.started_at:%Y-%m-%d %H:%M} · {self.season} · {self.get_status_display()}"


class F15Settings(models.Model):
    """Who is left out of the F1.5 championship. A single row (pk=1), edited in the admin."""

    class Mode(models.TextChoices):
        AUTO = "auto", _("Авто: топ-4 Кубка конструкторов")
        MANUAL = "manual", _("Вручную")

    mode = models.CharField(_("режим"), max_length=6, choices=Mode.choices, default=Mode.AUTO)
    excluded_teams = models.ManyToManyField(
        Team,
        blank=True,
        related_name="+",
        verbose_name=_("исключённые команды"),
        help_text=_("Используется только в ручном режиме. Нужен при равенстве очков на границе 4/5."),
    )

    class Meta:
        verbose_name = _("настройки F1.5")
        verbose_name_plural = _("настройки F1.5")

    def __str__(self):
        return str(_("Настройки F1.5"))

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)

    @classmethod
    def load(cls) -> "F15Settings":
        obj, _created = cls.objects.get_or_create(pk=1)
        return obj
