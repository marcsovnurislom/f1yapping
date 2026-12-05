"""Stage 6: the front page from real data, the feed, search, popular this week, author pages."""

from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from accounts.roles import AUTHOR, ensure_roles
from f1data.models import Driver, Team
from news import selectors, services
from news.models import Article, Comment, DailyViews
from tests.test_news import make_user, picture


@pytest.fixture(autouse=True)
def media(tmp_path, settings):
    settings.MEDIA_ROOT = tmp_path / "media"
    settings.LANGUAGE_CODE = "ru"


@pytest.fixture
def writer(db):
    ensure_roles()
    return make_user("writer", AUTHOR)


def story(author, n: int, *, hours_ago: float = 0, cover=False, **fields) -> Article:
    article = Article.objects.create(
        title=fields.pop("title", f"Новость номер {n}"),
        slug=fields.pop("slug", f"news-{n}"),
        lead=fields.pop("lead", f"Лид {n}."),
        author=author,
        cover_alt="Фото",
        body=fields.pop("body", {"blocks": [{"type": "paragraph", "data": {"text": f"Текст {n}."}}]}),
        **fields,
    )
    if cover:
        services.save_cover(article, services.crop_cover(services.read_image(picture())))
    return services.publish(article, timezone.now() - timedelta(hours=hours_ago))


# ---------- the front page ----------


def test_front_page_without_articles_says_so(client, db):
    html = client.get(reverse("core:home")).content.decode()
    assert "Номер ещё в типографии" in html
    assert "breaking" not in html


def test_front_page_is_built_from_articles(client, writer):
    for n in range(9):
        story(writer, n, hours_ago=n, cover=n < 2)
    draft = Article.objects.create(title="Секретный черновик", slug="draft", author=writer)
    html = client.get(reverse("core:home")).content.decode()
    hero = Article.objects.get(slug="news-0")
    assert f'<h1 class="headline"><a href="{hero.get_absolute_url()}">' in html  # the newest is on top
    grid = html.split('id="news-title"')[1].split("</section>")[0]
    assert grid.count('class="clip') == 6  # the next six
    assert "news-1/" in grid and "news-6/" in grid and "news-7/" not in grid
    assert grid.count('class="clip wide"') == 2
    assert 'class="breaking"' in html and "Новость номер 7" in html  # the ticker
    assert draft.title not in html


def test_radio_plays_readers_comments(client, writer):
    article = story(writer, 1)
    reader = make_user("fan")
    Comment.objects.create(article=article, author=reader, text="Перехвачено!")
    Comment.objects.create(article=article, author=reader, text="Спрятано", is_hidden=True)
    html = client.get(reverse("core:home")).content.decode()
    assert "Перехвачено!" in html and "Спрятано" not in html
    assert '"fan \\u00b7 ' in html or "fan · " in html  # the data for the bubbles


def test_front_page_uses_few_queries(client, writer, django_assert_max_num_queries):
    for n in range(8):
        story(writer, n, hours_ago=n)
    client.get(reverse("core:home"))  # warm the standings cache
    with django_assert_max_num_queries(20):
        client.get(reverse("core:home"))


# ---------- views and popular ----------


def test_a_read_counts_once_per_session(client, writer):
    article = story(writer, 1)
    for _ in range(3):
        client.get(article.get_absolute_url())
    article.refresh_from_db()
    assert article.views == 1
    assert DailyViews.objects.get(article=article).views == 1
    client.session.flush()
    other = client.__class__()
    other.get(article.get_absolute_url())
    article.refresh_from_db()
    assert article.views == 2


def test_the_author_reading_does_not_count(client, writer):
    article = story(writer, 1)
    client.force_login(writer)
    client.get(article.get_absolute_url())
    article.refresh_from_db()
    assert article.views == 0


def test_popular_this_week(writer):
    old, hot, cold = story(writer, 1), story(writer, 2), story(writer, 3)
    today = timezone.now().date()
    DailyViews.objects.create(article=old, day=today - timedelta(days=9), views=500)  # last month
    DailyViews.objects.create(article=hot, day=today, views=7)
    DailyViews.objects.create(article=hot, day=today - timedelta(days=6), views=3)
    DailyViews.objects.create(article=cold, day=today, views=2)
    popular = selectors.popular_week(5)
    assert [a.slug for a in popular] == ["news-2", "news-3"]
    assert popular[0].week == 10


def test_popular_shows_on_the_front_page(client, writer):
    article = story(writer, 1)
    DailyViews.objects.create(article=article, day=timezone.now().date(), views=4)
    html = client.get(reverse("core:home")).content.decode()
    assert "Прочтений за неделю: 4" in html


# ---------- the feed ----------


def test_feed_filters(client, writer):
    team = Team.objects.create(api_id="haas", name="Haas F1 Team", color="#b6babd")
    driver = Driver.objects.create(api_id="ocon", given_name="Esteban", family_name="Ocon")
    tagged = story(writer, 1, title="Про Haas")
    tagged.teams.add(team)
    tagged.drivers.add(driver)
    story(writer, 2, title="English story", lang="en")
    story(writer, 3, title="Просто новость")
    url = reverse("news:list")
    assert "Про Haas" in client.get(url, {"team": "haas"}).content.decode()
    assert "Просто новость" not in client.get(url, {"team": "haas"}).content.decode()
    assert "Просто новость" not in client.get(url, {"driver": "ocon"}).content.decode()
    en = client.get(url, {"lang": "en"}).content.decode()
    assert "English story" in en and "Про Haas" not in en
    page = client.get(url).content.decode()
    assert 'value="haas"' in page and 'value="ocon"' in page  # only tags that have articles
    empty = client.get(url, {"team": "haas", "lang": "en"}).content.decode()
    assert "По этому фильтру пусто" in empty
    assert client.get(url, {"lang": "xx"}).status_code == 200


def test_feed_load_more_over_htmx(client, writer):
    for n in range(14):
        story(writer, n, hours_ago=n)
    first = client.get(reverse("news:list")).content.decode()
    assert first.count('class="clip') == 12
    assert 'hx-get="?page=2&amp;more=1"' in first
    more = client.get(reverse("news:list"), {"page": 2, "more": 1}, HTTP_HX_REQUEST="true").content.decode()
    assert 'hx-swap-oob="beforeend:#feed-grid"' in more
    assert more.count('class="clip') == 2 and "<html" not in more
    no_js = client.get(reverse("news:list"), {"page": 2}).content.decode()  # without JS: a normal page
    assert "<html" in no_js and "Новее" in no_js


def test_feed_keeps_filters_in_links(writer):
    flt = selectors.FeedFilter.from_query({"lang": "ru", "team": "haas", "junk": "x"})
    assert flt.query() == "lang=ru&team=haas"
    assert flt.query(lang="", page=2) == "team=haas&page=2"
    assert flt.active and not selectors.FeedFilter().active


# ---------- search ----------


def test_search_finds_title_lead_and_body(client, writer):
    story(writer, 1, title="Сейфти-кар снова лидирует", lead="Без очков.")
    story(writer, 2, title="Другое", lead="Пилот Стюардов удивил.")
    story(
        writer,
        3,
        title="Третье",
        body={"blocks": [{"type": "paragraph", "data": {"text": "Механики МОЛЧАТ."}}]},
    )
    Article.objects.create(title="Сейфти-кар в черновике", slug="hidden", author=writer)
    found = lambda q: [a.slug for a in selectors.search(q)]  # noqa: E731
    assert found("сейфти") == ["news-1"]
    assert found("СТЮАРДОВ") == ["news-2"]
    assert found("механики молчат") == ["news-3"]
    assert found("болид") == []
    assert found("x") == []
    html = client.get(reverse("news:search"), {"q": "сейфти"}).content.decode()
    assert "Найдено статей: 1." in html and "Сейфти-кар снова лидирует" in html
    assert "Слишком коротко" in client.get(reverse("news:search"), {"q": "a"}).content.decode()
    assert "Ничего не нашлось" in client.get(reverse("news:search"), {"q": "zzzz"}).content.decode()
    assert client.get(reverse("news:search")).status_code == 200


def test_search_link_in_the_header(client, db):
    assert reverse("news:search") in client.get(reverse("core:home")).content.decode()


def test_search_text_follows_edits(writer):
    article = story(writer, 1)
    article.body = {"blocks": [{"type": "paragraph", "data": {"text": "Новое Слово"}}]}
    article.save(update_fields=["body"])
    article.refresh_from_db()
    assert "новое слово" in article.search_text


# ---------- authors, tags, credits ----------


def test_author_page(client, writer):
    story(writer, 1)
    story(writer, 2)
    Article.objects.create(title="Черновик автора", slug="d", author=writer)
    html = client.get(reverse("news:author", args=["writer"])).content.decode()
    assert "Новость номер 1" in html and "Черновик автора" not in html
    assert "<dd>2</dd>" in html
    assert (
        reverse("news:author", args=["writer"])
        in client.get(Article.objects.get(slug="news-1").get_absolute_url()).content.decode()
    )


def test_author_page_is_not_for_readers(client, writer):
    make_user("fan")
    assert client.get(reverse("news:author", args=["fan"])).status_code == 404
    assert client.get(reverse("news:author", args=["nobody"])).status_code == 404


def test_new_author_without_articles_has_an_empty_page(client, writer):
    assert "Пока ни строчки" in client.get(reverse("news:author", args=["writer"])).content.decode()


def test_demo_photos_are_credited(client, writer):
    story(writer, 1, is_demo=True)
    assert "Wikimedia Commons" in client.get(reverse("news:list")).content.decode()
    Article.objects.update(is_demo=False)
    assert "Wikimedia Commons" not in client.get(reverse("news:list")).content.decode()
