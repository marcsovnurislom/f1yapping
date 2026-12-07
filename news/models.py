"""News: articles with an Editor.js body, a 16:9 cover, comments and reactions."""

from __future__ import annotations

from django.conf import settings
from django.db import models
from django.db.models import Count, Q
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext_lazy as _


class ArticleQuerySet(models.QuerySet):
    def public(self, now=None):
        """What readers see: published, plus scheduled ones whose time has come (even if the
        scheduler has not flipped them yet)."""
        now = now or timezone.now()
        return self.filter(
            status__in=[Article.Status.PUBLISHED, Article.Status.SCHEDULED], published_at__lte=now
        )

    def counts_by_status(self, **filters) -> dict[str, int]:
        rows = self.filter(**filters).values("status").annotate(n=Count("id"))
        counts = {status: 0 for status in Article.Status.values}
        counts.update({row["status"]: row["n"] for row in rows})
        return counts


class Article(models.Model):
    class Status(models.TextChoices):
        DRAFT = "draft", _("Черновик")
        SCHEDULED = "scheduled", _("Запланирована")
        PUBLISHED = "published", _("Опубликована")
        ARCHIVED = "archived", _("В архиве")

    class Stamp(models.TextChoices):
        SATIRE = "satire", _("Сатира")
        ALMOST = "almost", _("Почти правда")

    class Lang(models.TextChoices):
        RU = "ru", "RU"
        EN = "en", "EN"

    title = models.CharField(_("заголовок"), max_length=200)
    slug = models.SlugField(max_length=220, unique=True)
    lead = models.CharField(_("лид"), max_length=400, blank=True)
    lang = models.CharField(_("язык"), max_length=2, choices=Lang.choices, default=Lang.RU)
    stamp = models.CharField(_("метка"), max_length=10, choices=Stamp.choices, default=Stamp.SATIRE)
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name="articles",
        verbose_name=_("автор"),
    )
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.DRAFT, db_index=True)
    published_at = models.DateTimeField(_("время публикации"), null=True, blank=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    body = models.JSONField(default=dict, blank=True)  # {"blocks": [...]} from Editor.js, cleaned
    # the cover, cropped to 16:9 and saved as WebP in three widths
    cover_lg = models.ImageField(upload_to="news/covers/", blank=True)
    cover_md = models.ImageField(upload_to="news/covers/", blank=True)
    cover_sm = models.ImageField(upload_to="news/covers/", blank=True)
    cover_w = models.PositiveIntegerField(null=True, blank=True, editable=False)  # size of cover_lg
    cover_h = models.PositiveIntegerField(null=True, blank=True, editable=False)
    cover_alt = models.CharField(_("что на обложке"), max_length=200, blank=True)
    drivers = models.ManyToManyField("f1data.Driver", blank=True, related_name="articles")
    teams = models.ManyToManyField("f1data.Team", blank=True, related_name="articles")
    is_demo = models.BooleanField(default=False, help_text=_("Тестовая статья из seed_demo"))
    # lower-cased title + lead + body text: search on any database (SQLite cannot lower Cyrillic)
    search_text = models.TextField(blank=True, editable=False)
    views = models.PositiveIntegerField(default=0, editable=False)  # all time, one per session

    objects = ArticleQuerySet.as_manager()

    class Meta:
        ordering = ["-published_at", "-created_at"]
        verbose_name = _("статья")
        verbose_name_plural = _("статьи")

    def __str__(self):
        return self.title

    def save(self, *args, **kwargs):
        from .services import body_text

        self.search_text = " ".join((self.title, self.lead, body_text(self.body))).lower()
        if kwargs.get("update_fields") is not None and "body" in kwargs["update_fields"]:
            kwargs["update_fields"] = {*kwargs["update_fields"], "search_text"}
        super().save(*args, **kwargs)

    def get_absolute_url(self) -> str:
        return reverse("news:detail", args=[self.slug])

    @property
    def is_public(self) -> bool:
        return (
            self.status in (self.Status.PUBLISHED, self.Status.SCHEDULED)
            and self.published_at is not None
            and self.published_at <= timezone.now()
        )

    @property
    def has_cover(self) -> bool:
        return bool(self.cover_lg)

    @property
    def cover_srcset(self) -> str:
        parts = []
        for field in (self.cover_sm, self.cover_md, self.cover_lg):
            if field:
                parts.append(f"{field.url} {field.name.rsplit('-', 1)[-1].split('.')[0]}w")
        return ", ".join(parts)


class DailyViews(models.Model):
    """Reads per article per day (UTC), for "popular this week"."""

    article = models.ForeignKey(Article, on_delete=models.CASCADE, related_name="daily_views")
    day = models.DateField(db_index=True)
    views = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["article", "day"], name="one_row_per_article_day")]
        verbose_name = _("просмотры за день")
        verbose_name_plural = _("просмотры за день")

    def __str__(self):
        return f"{self.article_id} {self.day}: {self.views}"


class ArticleImage(models.Model):
    """A picture inside an article body (uploaded from the editor, saved as WebP)."""

    file = models.ImageField(upload_to="news/body/%Y/%m/")
    width = models.PositiveIntegerField(null=True, editable=False)
    height = models.PositiveIntegerField(null=True, editable=False)
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = _("картинка статьи")
        verbose_name_plural = _("картинки статей")

    def __str__(self):
        return self.file.name


class CommentQuerySet(models.QuerySet):
    def visible_to(self, user):
        from accounts.roles import is_admin

        return self if is_admin(user) else self.filter(is_hidden=False)


class Comment(models.Model):
    article = models.ForeignKey(Article, on_delete=models.CASCADE, related_name="comments")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="comments")
    text = models.TextField(_("комментарий"), max_length=2000)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    edited_at = models.DateTimeField(null=True, blank=True)
    is_hidden = models.BooleanField(_("скрыт модератором"), default=False)

    objects = CommentQuerySet.as_manager()

    class Meta:
        ordering = ["created_at"]
        verbose_name = _("комментарий")
        verbose_name_plural = _("комментарии")

    def __str__(self):
        return f"{self.author} → {self.article}: {self.text[:40]}"


class Reaction(models.Model):
    class Kind(models.TextChoices):
        BOX = "box", _("Box box")
        FERRARI = "ferrari", _("Стратегия Ferrari")
        DNF = "dnf", _("DNF мозга")
        DOUBLE = "double", _("Чемпионский дубль")

    EMOJI = {"box": "🏎️", "ferrari": "🧀", "dnf": "🫠", "double": "🏆"}

    article = models.ForeignKey(Article, on_delete=models.CASCADE, related_name="reactions")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="reactions")
    kind = models.CharField(max_length=10, choices=Kind.choices)
    created_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["article", "user"], name="one_reaction_per_user")]
        verbose_name = _("реакция")
        verbose_name_plural = _("реакции")

    def __str__(self):
        return f"{self.user} {self.kind} {self.article_id}"


def reaction_counts(article: Article) -> dict[str, int]:
    found = article.reactions.aggregate(
        **{kind: Count("id", filter=Q(kind=kind)) for kind in Reaction.Kind.values}
    )
    return {kind: found[kind] for kind in Reaction.Kind.values}


class TelegramPost(models.Model):
    """An article queued for the Telegram channel. Sent by the scheduler (`telegram_post`),
    never inside a web request; a failed send is retried a few times."""

    class Status(models.TextChoices):
        PENDING = "pending", _("ждёт")
        SENT = "sent", _("отправлен")
        FAILED = "failed", _("не отправлен")

    article = models.OneToOneField(Article, on_delete=models.CASCADE, related_name="telegram_post")
    status = models.CharField(_("статус"), max_length=8, choices=Status.choices, default=Status.PENDING)
    attempts = models.PositiveSmallIntegerField(_("попыток"), default=0)
    message_id = models.BigIntegerField(_("id сообщения"), null=True, blank=True)
    error = models.TextField(_("ошибка"), blank=True)
    created_at = models.DateTimeField(_("в очереди с"), auto_now_add=True)
    sent_at = models.DateTimeField(_("отправлен"), null=True, blank=True)

    class Meta:
        ordering = ["created_at"]
        verbose_name = _("пост в Telegram")
        verbose_name_plural = _("посты в Telegram")

    def __str__(self):
        return f"{self.article} · {self.get_status_display()}"
