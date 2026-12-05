"""sitemap.xml: every public page in both languages, with hreflang alternates."""

from django.contrib.sitemaps import Sitemap
from django.urls import reverse


class I18nSitemap(Sitemap):
    i18n = True
    alternates = True
    x_default = True


class StaticPages(I18nSitemap):
    changefreq = "daily"

    def items(self):
        return [
            ("core:home", 1.0),
            ("news:list", 0.9),
            ("standings:f1", 0.8),
            ("standings:f15", 0.8),
            ("schedule:index", 0.7),
            ("schedule:past", 0.6),
            ("standings:lab", 0.7),
            ("predictions:index", 0.6),
            ("predictions:table", 0.5),
        ]

    def location(self, item):
        return reverse(item[0])

    def priority(self, item):
        return item[1]


class Articles(I18nSitemap):
    changefreq = "weekly"
    priority = 0.8
    limit = 5000

    def items(self):
        from news.models import Article

        return Article.objects.public().only("slug", "updated_at", "published_at").order_by("-published_at")

    def lastmod(self, item):
        return item.updated_at


class Authors(I18nSitemap):
    changefreq = "weekly"
    priority = 0.4

    def items(self):
        from accounts.models import User
        from news.models import Article

        return (
            User.objects.filter(articles__in=Article.objects.public())
            .distinct()
            .order_by("username")
            .only("username")
        )

    def location(self, item):
        return reverse("news:author", args=[item.username])


class Season(I18nSitemap):
    """Drivers, teams and rounds of the current season."""

    changefreq = "weekly"
    priority = 0.5

    def items(self):
        from f1data.models import Driver, Race, Result, Team
        from f1data.selectors import current_season

        year = current_season()
        if not year:
            return []
        results = Result.objects.filter(race__season_id=year)
        drivers = Driver.objects.filter(pk__in=results.values("driver")).order_by("api_id")
        teams = Team.objects.filter(pk__in=results.values("team")).order_by("api_id")
        races = Race.objects.filter(season_id=year).order_by("round")
        return (
            [("standings:driver", [d.api_id]) for d in drivers]
            + [("standings:team", [t.api_id]) for t in teams]
            + [("schedule:round", [r.season_id, r.round]) for r in races]
        )

    def location(self, item):
        return reverse(item[0], args=item[1])


SITEMAPS = {"pages": StaticPages, "articles": Articles, "authors": Authors, "season": Season}
