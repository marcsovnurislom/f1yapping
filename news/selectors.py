"""Read-only news queries for the pages: the front page, the feed, search, popular, authors."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta

from django.db import connection, transaction
from django.db.models import Count, F, Q, QuerySet, Sum
from django.utils import timezone

from .models import Article, Comment, DailyViews

POPULAR_DAYS = 7
SEEN_KEY = "news_seen"
SEEN_LIMIT = 300  # article ids remembered per session


def cards(qs: QuerySet | None = None) -> QuerySet:
    """Public articles shaped for cards: author joined, visible comments counted, newest first.

    The order is spelled out: with an aggregate (GROUP BY) Django drops Meta.ordering."""
    qs = Article.objects.public() if qs is None else qs
    return (
        qs.select_related("author")
        .prefetch_related("teams")
        .annotate(n_comments=Count("comments", filter=Q(comments__is_hidden=False), distinct=True))
        .order_by("-published_at", "-created_at")
    )


def photo_credits(articles) -> str:
    """Demo articles use CC photos: the footer credits them whenever one is on the page."""
    from core.concepts import PHOTO_CREDITS

    return PHOTO_CREDITS if any(getattr(a, "is_demo", False) for a in articles) else ""


def latest(limit: int, exclude: tuple[int, ...] = ()) -> list[Article]:
    return list(cards().exclude(pk__in=exclude)[:limit])


def popular_week(limit: int = 5, now=None) -> list[Article]:
    """Most read in the last 7 days (one read per session). Ties: the fresher article first."""
    since = (now or timezone.now()).date() - timedelta(days=POPULAR_DAYS - 1)
    return list(
        cards()
        .annotate(week=Sum("daily_views__views", filter=Q(daily_views__day__gte=since)))
        .filter(week__gt=0)
        .order_by("-week", "-published_at")[:limit]
    )


def latest_comments(limit: int = 6) -> list[Comment]:
    return list(
        Comment.objects.filter(is_hidden=False, article__in=Article.objects.public())
        .select_related("author", "article")
        .order_by("-created_at")[:limit]
    )


def count_view(request, article: Article, now=None) -> bool:
    """One read per article per session. Returns True if it was counted."""
    seen = request.session.get(SEEN_KEY, [])
    if article.pk in seen:
        return False
    request.session[SEEN_KEY] = [*seen[-(SEEN_LIMIT - 1) :], article.pk]
    day = (now or timezone.now()).date()
    with transaction.atomic():
        Article.objects.filter(pk=article.pk).update(views=F("views") + 1)
        row, _ = DailyViews.objects.get_or_create(article=article, day=day)
        DailyViews.objects.filter(pk=row.pk).update(views=F("views") + 1)
    return True


# ---------- the feed ----------


@dataclass
class FeedFilter:
    lang: str = ""
    driver: str = ""  # api_id
    team: str = ""

    @classmethod
    def from_query(cls, params) -> FeedFilter:
        lang = params.get("lang", "")
        return cls(
            lang=lang if lang in Article.Lang.values else "",
            driver=params.get("driver", "")[:64],
            team=params.get("team", "")[:64],
        )

    def apply(self, qs: QuerySet) -> QuerySet:
        if self.lang:
            qs = qs.filter(lang=self.lang)
        if self.driver:
            qs = qs.filter(drivers__api_id=self.driver)
        if self.team:
            qs = qs.filter(teams__api_id=self.team)
        return qs

    def query(self, **override) -> str:
        """The filter as a query string, for links that keep it (pages, chips)."""
        from urllib.parse import urlencode

        values = {"lang": self.lang, "driver": self.driver, "team": self.team, **override}
        return urlencode({k: v for k, v in values.items() if v})

    @property
    def active(self) -> bool:
        return bool(self.lang or self.driver or self.team)


def feed(flt: FeedFilter) -> QuerySet:
    return flt.apply(cards())


def tag_choices() -> dict:
    """Teams and drivers that have public articles, for the feed filter."""
    from f1data.models import Driver, Team

    public = Article.objects.public()
    return {
        "teams": list(Team.objects.filter(articles__in=public).distinct().order_by("name")),
        "drivers": list(Driver.objects.filter(articles__in=public).distinct().order_by("family_name")),
    }


# ---------- search ----------

MIN_QUERY = 2


def search(q: str) -> QuerySet:
    """PostgreSQL: full-text search with ranking (title weighs most). Anything else (SQLite for
    a quick local start): every word must appear in the lower-cased text."""
    q = " ".join(q.split())[:100]
    if len(q) < MIN_QUERY:
        return Article.objects.none()
    if connection.vendor == "postgresql":
        from django.contrib.postgres.search import SearchQuery, SearchRank, SearchVector

        vector = (
            SearchVector("title", weight="A", config="simple")
            + SearchVector("lead", weight="B", config="simple")
            + SearchVector("search_text", weight="C", config="simple")
        )
        query = SearchQuery(q, search_type="websearch", config="simple")
        prefix = SearchQuery(
            " & ".join(f"{word}:*" for word in _words(q)), search_type="raw", config="simple"
        )
        return (
            cards()
            .annotate(rank=SearchRank(vector, query | prefix))
            .filter(Q(rank__gt=0))
            .order_by("-rank", "-published_at")
        )
    qs = cards()
    for word in _words(q):
        qs = qs.filter(search_text__contains=word)
    return qs


def _words(q: str) -> list[str]:
    cleaned = "".join(ch if ch.isalnum() else " " for ch in q.lower())
    return [w for w in cleaned.split() if w][:8]
