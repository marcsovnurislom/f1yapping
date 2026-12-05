"""Stage 9: search engines, share cards, RSS, error pages, Telegram autoposting, inline CSS.

Telegram is never contacted: every test that reaches `send` replaces urllib's urlopen.
"""

import importlib
import io
import json
import re
from datetime import timedelta
from unittest import mock
from xml.etree import ElementTree

import pytest
from django.core.cache import cache
from django.core.management import call_command
from django.urls import clear_url_caches, reverse
from django.utils import timezone

import config.urls
from core.seo import share_tags
from news import services, telegram
from news.models import Article, TelegramPost
from tests.test_news import make_user, ready_article

# ---------- helpers ----------


@pytest.fixture(autouse=True)
def media(tmp_path, settings):
    settings.MEDIA_ROOT = tmp_path / "media"
    settings.LANGUAGE_CODE = "ru"
    settings.SITE_URL = ""
    settings.TELEGRAM_BOT_TOKEN = ""
    settings.TELEGRAM_CHAT_ID = ""
    return settings.MEDIA_ROOT


@pytest.fixture
def writer(db):
    from accounts.roles import AUTHOR, ensure_roles

    ensure_roles()
    return make_user("writer", AUTHOR)


def article(writer, **fields) -> Article:
    return ready_article(writer, **fields)


def public(writer, **fields) -> Article:
    return services.publish(article(writer, **fields))


@pytest.fixture
def telegram_on(settings):
    settings.TELEGRAM_BOT_TOKEN = "123:test-token"
    settings.TELEGRAM_CHAT_ID = "@test_channel"
    settings.SITE_URL = "https://f1yapping.example"


def head(html: str) -> str:
    return html.split("</head>", 1)[0]


def meta(html: str, attr: str, name: str) -> list[str]:
    return re.findall(rf'<meta {attr}="{re.escape(name)}" content="([^"]*)"', head(html))


def link(html: str, rel: str) -> list[str]:
    return re.findall(rf'<link rel="{rel}"[^>]*href="([^"]*)"', head(html))


# ---------- head: canonical, hreflang, share cards ----------


def test_home_head_has_canonical_hreflang_and_card(client, db):
    html = client.get("/ru/").content.decode()
    assert link(html, "canonical") == ["http://testserver/ru/"]
    alternates = dict(re.findall(r'<link rel="alternate" hreflang="([^"]+)" href="([^"]+)"', html))
    assert alternates == {
        "ru": "http://testserver/ru/",
        "en": "http://testserver/en/",
        "x-default": "http://testserver/ru/",
    }
    assert meta(html, "property", "og:locale") == ["ru_RU"]
    assert meta(html, "property", "og:image") == ["http://testserver/static/img/og-default.png"]
    assert meta(html, "name", "twitter:card") == ["summary_large_image"]
    # the middleware copied <title> (without the site suffix) and the description
    assert meta(html, "property", "og:title") and meta(html, "name", "twitter:title")
    assert meta(html, "property", "og:description") == meta(html, "name", "description")
    assert 'type="application/rss+xml"' in html


def test_english_page_uses_english_locale_and_picture(client, db):
    html = client.get("/en/").content.decode()
    assert meta(html, "property", "og:locale") == ["en_US"]
    assert meta(html, "property", "og:image") == ["http://testserver/static/img/og-default-en.png"]
    assert link(html, "canonical") == ["http://testserver/en/"]


def test_site_url_wins_over_the_request_host(client, db, settings):
    settings.SITE_URL = "https://f1yapping.example/"
    html = client.get("/ru/").content.decode()
    assert link(html, "canonical") == ["https://f1yapping.example/ru/"]


def test_canonical_keeps_only_a_real_page_number(client, db):
    html = client.get("/ru/news/?page=2&lang=ru&utm_source=x").content.decode()
    assert link(html, "canonical") == ["http://testserver/ru/news/?page=2"]
    for junk in ("?page=1", "?page=abc", "?page=%22%3E"):
        html = client.get("/ru/news/" + junk).content.decode()
        assert link(html, "canonical") == ["http://testserver/ru/news/"]


def test_share_tags_do_not_override_the_page():
    page = (
        '<head><title>Новость · F(1Y)apping</title><meta name="description" content="Лид">'
        '<meta property="og:title" content="Своё"></head>'
    )
    tags = share_tags(page, "F(1Y)apping")
    assert "og:title" not in tags and "twitter:title" not in tags
    assert '<meta property="og:description" content="Лид">' in tags
    only_title = share_tags("<head><title>Новость · F(1Y)apping</title></head>", "F(1Y)apping")
    assert '<meta property="og:title" content="Новость">' in only_title


def test_middleware_leaves_htmx_and_errors_alone(client, db):
    fragment = client.get("/ru/news/?page=2", headers={"HX-Request": "true"}).content.decode()
    assert "og:title" not in fragment
    missing = client.get("/ru/no-such-page/").content.decode()
    assert 'property="og:title"' not in missing


@pytest.mark.parametrize(
    "url",
    ["/ru/accounts/login/", "/ru/accounts/signup/", "/ru/news/search/", "/ru/soon/lab/"],
)
def test_service_pages_are_noindex(client, db, url):
    response = client.get(url, {"q": "кран"} if "search" in url else None)
    assert response.status_code == 200
    assert '<meta name="robots" content="noindex' in response.content.decode()


def test_public_pages_are_indexable(client, db):
    for url in ("/ru/", "/ru/news/", "/en/news/"):
        response = client.get(url)
        assert response.status_code == 200
        assert 'name="robots"' not in head(response.content.decode()), url


# ---------- the article: Open Graph article card and JSON-LD ----------


def test_article_has_article_card_and_news_article_ld(client, writer):
    story = public(writer, title="Болид уехал на кране")
    html = client.get(story.get_absolute_url()).content.decode()
    assert meta(html, "property", "og:type") == ["article"]
    image = meta(html, "property", "og:image")[0]
    assert image.startswith("http://testserver/media/") and image.endswith(".webp")
    assert meta(html, "property", "og:image:alt") == ["Болид на кране"]
    assert meta(html, "property", "article:published_time")
    raw = re.search(r'<script type="application/ld\+json">(.*?)</script>', html, re.S).group(1)
    ld = json.loads(raw)
    assert ld["@type"] == "NewsArticle"
    assert ld["headline"] == "Болид уехал на кране"
    assert ld["mainEntityOfPage"]["@id"] == f"http://testserver{story.get_absolute_url()}"
    assert ld["author"]["name"] == "writer"
    assert ld["publisher"]["logo"]["url"].endswith(".png")
    assert ld["image"] and all(url.startswith("http://testserver/") for url in ld["image"])


def test_ld_json_cannot_close_the_script(client, writer):
    story = public(writer, title="</script><script>alert(1)</script>")
    html = client.get(story.get_absolute_url()).content.decode()
    raw = re.search(r'<script type="application/ld\+json">(.*?)</script>', html, re.S).group(1)
    assert "<" not in raw and json.loads(raw)["headline"].startswith("</script>")


def test_preview_of_a_draft_is_noindex_without_ld(client, writer):
    draft = article(writer)
    client.force_login(writer)
    html = client.get(draft.get_absolute_url()).content.decode()
    assert '<meta name="robots" content="noindex, nofollow">' in html
    assert "application/ld+json" not in html


# ---------- robots, sitemap, favicon ----------


def test_robots_txt(client, db, settings):
    settings.SITE_URL = "https://f1yapping.example"
    response = client.get("/robots.txt")
    text = response.content.decode()
    assert response.status_code == 200 and response["Content-Type"].startswith("text/plain")
    assert "Disallow: /*/accounts/" in text and "Disallow: /*/news/write/" in text
    assert "Sitemap: https://f1yapping.example/sitemap.xml" in text
    assert "Disallow: /ru/" not in text and "\nDisallow: /\n" not in text


def test_sitemap_lists_both_languages_and_public_articles_only(client, writer):
    story = public(writer, slug="na-krane")
    article(writer, slug="chernovik")
    cache.clear()  # the sitemap is cached for an hour
    response = client.get("/sitemap.xml")
    assert response.status_code == 200
    root = ElementTree.fromstring(response.content)
    ns = {"s": "http://www.sitemaps.org/schemas/sitemap/0.9", "x": "http://www.w3.org/1999/xhtml"}
    locs = [u.find("s:loc", ns).text for u in root.findall("s:url", ns)]
    assert "http://testserver/ru/" in locs and "http://testserver/en/" in locs
    assert f"http://testserver{story.get_absolute_url()}" in locs
    assert not any("chernovik" in loc for loc in locs)
    assert not any("/accounts/" in loc or "/write/" in loc for loc in locs)
    home = next(u for u in root.findall("s:url", ns) if u.find("s:loc", ns).text == "http://testserver/ru/")
    langs = {a.get("hreflang") for a in home.findall("x:link", ns)}
    assert {"ru", "en", "x-default"} <= langs


def test_favicon_redirects_to_the_static_icon(client, db):
    response = client.get("/favicon.ico")
    assert response.status_code in (301, 302) and response["Location"].endswith("favicon.ico")


# ---------- RSS ----------


def test_rss_has_public_articles_with_absolute_links_and_covers(client, writer):
    story = public(writer, title="Болид уехал на кране", slug="na-krane")
    article(writer, title="Черновик", slug="chernovik")
    response = client.get(reverse("news:rss"))
    assert response.status_code == 200
    assert response["Content-Type"].startswith("application/rss+xml")
    channel = ElementTree.fromstring(response.content).find("channel")
    items = channel.findall("item")
    assert [i.findtext("title") for i in items] == ["Болид уехал на кране"]
    assert items[0].findtext("link") == f"http://testserver{story.get_absolute_url()}"
    enclosure = items[0].find("enclosure")
    assert enclosure.get("url").startswith("http://testserver/media/")
    assert enclosure.get("type") == "image/webp" and int(enclosure.get("length")) > 0
    assert items[0].findtext("category") == "Сатира"


def test_rss_in_english_is_titled_in_english(client, db):
    channel = ElementTree.fromstring(client.get("/en/news/rss/").content).find("channel")
    assert channel.findtext("title") == "F(1Y)apping: satirical Formula 1 news"


# ---------- error pages ----------


def test_404_is_in_the_site_style_with_a_joke(client, db):
    response = client.get("/ru/no-such-page/")
    html = response.content.decode()
    assert response.status_code == 404
    assert "error-code" in html and "404" in html and 'class="masthead' in html
    assert "сошла с трассы" in html.lower()
    assert '<meta name="robots" content="noindex' in html


def test_500_page_needs_no_context(client, db):
    from django.template.loader import render_to_string

    html = render_to_string("500.html")
    assert "500" in html and "Двигатель задымил" in html and "sborka" in html


def test_server_error_handler_renders_the_500_page(rf):
    from django.views.defaults import server_error

    response = server_error(rf.get("/ru/"))
    assert response.status_code == 500
    assert "Двигатель задымил" in response.content.decode()


# ---------- Telegram ----------


def fake_telegram(message_id=42, ok=True):
    """A stand-in for urlopen: records the request, answers like the Bot API."""
    calls = []

    class Answer(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    def urlopen(request, timeout):
        calls.append({"url": request.full_url, "body": json.loads(request.data), "timeout": timeout})
        reply = {"ok": True, "result": {"message_id": message_id}}
        if not ok:
            reply = {"ok": False, "description": "Bad Request: chat not found"}
        return Answer(json.dumps(reply).encode())

    return calls, urlopen


def test_nothing_is_queued_while_telegram_is_off(writer):
    public(writer)
    assert TelegramPost.objects.count() == 0
    assert telegram.send_pending() == (0, 0)


def test_publish_queues_once_and_send_posts_with_a_link(writer, telegram_on):
    story = public(writer, title="Болид <уехал> на кране")
    services.publish(story)  # publishing again does not queue again
    assert TelegramPost.objects.filter(article=story, status="pending").count() == 1
    calls, urlopen = fake_telegram(message_id=77)
    with mock.patch("news.telegram.urllib.request.urlopen", urlopen):
        assert telegram.send_pending() == (1, 0)
        assert telegram.send_pending() == (0, 0)  # sent once only
    assert len(calls) == 1
    body = calls[0]["body"]
    assert calls[0]["url"] == "https://api.telegram.org/bot123:test-token/sendMessage"
    assert body["chat_id"] == "@test_channel" and body["parse_mode"] == "HTML"
    assert body["text"].startswith("<b>Болид &lt;уехал&gt; на кране</b>")
    assert f"https://f1yapping.example{story.get_absolute_url()}" in body["text"]
    post = TelegramPost.objects.get(article=story)
    assert post.status == "sent" and post.message_id == 77 and post.sent_at


def test_demo_and_unpublished_articles_are_never_posted(writer, telegram_on):
    public(writer, slug="demo", is_demo=True)
    assert TelegramPost.objects.count() == 0
    story = public(writer, slug="real")
    Article.objects.filter(pk=story.pk).update(status=Article.Status.ARCHIVED)
    calls, urlopen = fake_telegram()
    with mock.patch("news.telegram.urllib.request.urlopen", urlopen):
        assert telegram.send_pending() == (0, 0)
    assert calls == []
    assert TelegramPost.objects.get(article=story).status == "failed"


def test_failures_are_retried_then_given_up(writer, telegram_on):
    story = public(writer)
    calls, urlopen = fake_telegram(ok=False)
    with mock.patch("news.telegram.urllib.request.urlopen", urlopen):
        for _ in range(telegram.MAX_ATTEMPTS + 2):
            telegram.send_pending()
    post = TelegramPost.objects.get(article=story)
    assert len(calls) == telegram.MAX_ATTEMPTS
    assert post.status == "failed" and post.attempts == telegram.MAX_ATTEMPTS and post.error


def test_no_site_url_means_nothing_is_sent(writer, telegram_on, settings):
    public(writer)
    settings.SITE_URL = ""
    with mock.patch("news.telegram.urllib.request.urlopen") as urlopen:
        assert telegram.send_pending() == (0, 0)
    urlopen.assert_not_called()


def test_scheduled_articles_are_queued_when_they_go_out(writer, telegram_on):
    story = article(writer)
    services.schedule(story, timezone.now() + timedelta(minutes=5))
    assert TelegramPost.objects.count() == 0
    Article.objects.filter(pk=story.pk).update(published_at=timezone.now() - timedelta(minutes=1))
    assert services.publish_due() == 1
    assert TelegramPost.objects.filter(article=story, status="pending").exists()


def test_telegram_post_command_is_silent_when_off(db):
    out = io.StringIO()
    call_command("telegram_post", stdout=out)
    assert out.getvalue() == ""


# ---------- media and inline CSS ----------


def test_uploaded_media_served_only_when_allowed(client, writer, settings):
    story = public(writer)
    url = story.cover_md.url
    assert client.get(url).status_code == 404
    settings.SERVE_MEDIA = True
    try:
        importlib.reload(config.urls)
        clear_url_caches()
        assert client.get(url).status_code == 200
    finally:
        settings.SERVE_MEDIA = False
        importlib.reload(config.urls)
        clear_url_caches()


def test_css_is_linked_by_default_and_inlined_in_production(client, db, settings):
    from core.templatetags import styles

    html = head(client.get("/ru/").content.decode())
    assert '<link rel="stylesheet" href="/static/css/sborka.css">' in html
    settings.INLINE_CSS = True
    styles._inline.cache_clear()
    try:
        html = head(client.get("/ru/").content.decode())
    finally:
        styles._inline.cache_clear()
    assert 'rel="stylesheet"' not in html
    assert html.count("<style>") == 2
    assert 'url("/static/fonts/' in html and 'url("../' not in html
