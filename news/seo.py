"""Structured data and share cards for articles."""

from django.templatetags.static import static
from django.urls import reverse

from core.seo import absolute

from .models import Article


def cover_url(request, article: Article) -> str:
    return absolute(request, article.cover_lg.url) if article.has_cover else ""


def news_article_ld(request, article: Article) -> dict:
    """schema.org NewsArticle (JSON-LD), see https://developers.google.com/search/docs/appearance/structured-data/article"""
    from django.conf import settings

    url = absolute(request, article.get_absolute_url())
    data = {
        "@context": "https://schema.org",
        "@type": "NewsArticle",
        "headline": article.title[:110],
        "description": article.lead,
        "inLanguage": article.lang,
        "mainEntityOfPage": {"@type": "WebPage", "@id": url},
        "url": url,
        "datePublished": article.published_at.isoformat() if article.published_at else None,
        "dateModified": article.updated_at.isoformat() if article.updated_at else None,
        "publisher": {
            "@type": "Organization",
            "name": settings.SITE_NAME,
            "logo": {"@type": "ImageObject", "url": absolute(request, static("img/logo-512.png"))},
        },
        "genre": "satire",
    }
    if article.has_cover:
        data["image"] = [absolute(request, f.url) for f in (article.cover_lg, article.cover_md) if f]
    if article.author:
        data["author"] = {
            "@type": "Person",
            "name": article.author.username,
            "url": absolute(request, reverse("news:author", args=[article.author.username])),
        }
    else:
        data["author"] = {"@type": "Organization", "name": settings.SITE_NAME}
    return {k: v for k, v in data.items() if v not in (None, "")}
