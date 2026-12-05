"""RSS of the latest public articles: /ru/news/rss/ (interface language from the URL)."""

from django.contrib.syndication.views import Feed
from django.urls import reverse
from django.utils.feedgenerator import Rss201rev2Feed
from django.utils.translation import gettext as _

from .models import Article

ITEMS = 30


class LatestArticles(Feed):
    """Made per request (see `rss` below), so keeping the request on the instance is safe."""

    feed_type = Rss201rev2Feed

    def __call__(self, request, *args, **kwargs):
        self.request = request
        return super().__call__(request, *args, **kwargs)

    def title(self):
        from django.conf import settings

        return f"{settings.SITE_NAME}: {_('сатирические новости Формулы 1')}"

    def description(self):
        return _("Сатирические и почти правдивые новости Формулы 1 и чемпионата F1.5.")

    def link(self):
        return reverse("news:list")

    def items(self):
        return Article.objects.public().select_related("author").order_by("-published_at")[:ITEMS]

    def item_title(self, item: Article):
        return item.title

    def item_description(self, item: Article):
        return item.lead

    def item_pubdate(self, item: Article):
        return item.published_at

    def item_updateddate(self, item: Article):
        return item.updated_at

    def item_author_name(self, item: Article):
        return item.author.username if item.author else None

    def item_categories(self, item: Article):
        return [_("Сатира") if item.stamp == Article.Stamp.SATIRE else _("Почти правда")]

    def item_enclosure_url(self, item: Article):
        from core.seo import absolute

        return absolute(self.request, item.cover_md.url) if item.has_cover and item.cover_md else None

    def item_enclosure_length(self, item: Article):
        try:
            return item.cover_md.size
        except (OSError, ValueError):
            return 0

    item_enclosure_mime_type = "image/webp"


def rss(request):
    return LatestArticles()(request)
