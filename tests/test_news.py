"""Stage 5: accounts and roles, the news lifecycle, uploads, the body, comments and reactions."""

import io
import json
from datetime import timedelta

import pytest
from django.contrib.auth.models import Group
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from accounts.models import User
from accounts.roles import ADMIN, AUTHOR, READER, ensure_roles, is_admin, is_author, role_label
from news import services
from news.models import Article, ArticleImage, Comment, Reaction, reaction_counts

# ---------- helpers ----------


def picture(width=1920, height=1080, fmt="JPEG", name="photo.jpg", color=(200, 0, 20)) -> SimpleUploadedFile:
    out = io.BytesIO()
    Image.new("RGB", (width, height), color).save(out, fmt)
    return SimpleUploadedFile(name, out.getvalue(), content_type="image/jpeg")


@pytest.fixture(autouse=True)
def media(tmp_path, settings):
    settings.MEDIA_ROOT = tmp_path / "media"
    settings.LANGUAGE_CODE = "ru"
    return settings.MEDIA_ROOT


@pytest.fixture
def roles(db):
    ensure_roles()


def make_user(name, group=None, **extra) -> User:
    user = User.objects.create_user(username=name, password="pass-for-tests-1", **extra)
    if group:
        user.groups.add(Group.objects.get(name=group))
    return User.objects.get(pk=user.pk)


@pytest.fixture
def author(roles):
    return make_user("writer", AUTHOR)


@pytest.fixture
def reader(roles):
    return make_user("fan")


@pytest.fixture
def admin_user(roles):
    return make_user("boss", ADMIN)


def body_image(user) -> ArticleImage:
    return services.save_body_image(picture(1200, 800, name="inside.jpg"), user)


def ready_article(author, **fields) -> Article:
    article = Article.objects.create(
        title=fields.pop("title", "Болид уехал на кране"),
        slug=fields.pop("slug", "bolid"),
        lead="Лид статьи.",
        author=author,
        cover_alt="Болид на кране",
        body={"blocks": [{"type": "paragraph", "data": {"text": "Текст."}}]},
        **fields,
    )
    services.save_cover(article, services.crop_cover(services.read_image(picture())))
    return article


def published(author, **fields) -> Article:
    return services.publish(ready_article(author, **fields))


# ---------- accounts and roles ----------


def test_groups_exist_after_migrate(db):
    assert set(Group.objects.values_list("name", flat=True)) >= {READER, AUTHOR, ADMIN}
    assert Group.objects.get(name=ADMIN).permissions.filter(codename="change_comment").exists()


def test_signup_makes_a_reader_and_logs_in(client, roles):
    response = client.post(
        reverse("accounts:signup"),
        {"username": "newfan", "password1": "Very-long-pass-77", "password2": "Very-long-pass-77"},
    )
    assert response.status_code == 302
    user = User.objects.get(username="newfan")
    assert list(user.groups.values_list("name", flat=True)) == [READER]
    assert not is_author(user)
    assert client.get(reverse("accounts:profile")).status_code == 200


def test_signup_rejects_a_weak_password(client, roles):
    response = client.post(
        reverse("accounts:signup"), {"username": "weak", "password1": "12345678", "password2": "12345678"}
    )
    assert response.status_code == 200
    assert not User.objects.filter(username="weak").exists()


def test_login_and_logout(client, reader):
    response = client.post(reverse("accounts:login"), {"username": "fan", "password": "pass-for-tests-1"})
    assert response.status_code == 302
    page = client.get(reverse("core:home"))
    assert "fan" in page.content.decode()
    client.post(reverse("accounts:logout"))
    assert "_auth_user_id" not in client.session


def test_axes_locks_after_five_wrong_passwords(client, reader):
    for _ in range(5):
        client.post(reverse("accounts:login"), {"username": "fan", "password": "wrong"})
    response = client.post(reverse("accounts:login"), {"username": "fan", "password": "pass-for-tests-1"})
    assert response.status_code == 429
    assert "_auth_user_id" not in client.session


def test_admin_group_opens_the_admin(admin_user):
    assert admin_user.is_staff
    assert is_admin(admin_user) and is_author(admin_user)
    assert role_label(admin_user) == "Админ"


def test_profile_needs_login(client):
    response = client.get(reverse("accounts:profile"))
    assert response.status_code == 302 and "/accounts/login/" in response["Location"]


def test_header_shows_author_links(client, author):
    client.force_login(author)
    html = client.get(reverse("core:home")).content.decode()
    assert reverse("news:mine") in html and reverse("news:write") in html
    assert reverse("admin:index") not in html


# ---------- images ----------


def test_cover_is_cut_to_16_9_in_three_widths(author, media):
    article = ready_article(author)
    assert (article.cover_w, article.cover_h) == (1600, 900)
    assert Image.open(article.cover_md.path).size == (800, 450)
    assert Image.open(article.cover_sm.path).format == "WEBP"
    assert article.cover_srcset.count("w") >= 3 and "1600w" in article.cover_srcset


def test_crop_box_from_cropper_is_used():
    image = Image.new("RGB", (3000, 2000))
    assert services.crop_cover(image, (100, 200, 1600, 900)).size == (1600, 900)
    # not 16:9 → cut from the centre of that box
    assert services.crop_cover(image, (0, 0, 2000, 2000)).size == (2000, 1125)
    # outside the picture → clamped
    assert services.crop_cover(image, (2000, 1000, 5000, 5000)).size == (1000, 562)


def test_tiny_cover_is_refused():
    with pytest.raises(ValidationError):
        services.crop_cover(Image.new("RGB", (640, 360)))


def test_upload_checks_content_not_name(settings):
    fake = SimpleUploadedFile("cat.jpg", b"not an image at all", content_type="image/jpeg")
    with pytest.raises(ValidationError):
        services.read_image(fake)
    gif = io.BytesIO()
    Image.new("RGB", (900, 500)).save(gif, "GIF")
    with pytest.raises(ValidationError):
        services.read_image(SimpleUploadedFile("anim.png", gif.getvalue()))
    settings.NEWS_UPLOAD_MAX_BYTES = 100
    with pytest.raises(ValidationError):
        services.read_image(picture())


def test_png_with_transparency_becomes_rgb():
    out = io.BytesIO()
    Image.new("RGBA", (900, 506), (0, 0, 0, 0)).save(out, "PNG")
    image = services.read_image(SimpleUploadedFile("a.png", out.getvalue()))
    assert image.mode == "RGB" and image.getpixel((5, 5)) == (255, 255, 255)


def test_editor_upload_endpoint(client, author, reader):
    client.force_login(reader)
    assert client.post(reverse("news:upload_image"), {"image": picture()}).status_code == 403
    client.force_login(author)
    data = client.post(reverse("news:upload_image"), {"image": picture(2400, 1600)}).json()
    assert data["success"] == 1 and data["file"]["width"] == 1600
    bad = client.post(reverse("news:upload_image"), {"image": SimpleUploadedFile("x.jpg", b"nope")}).json()
    assert bad["success"] == 0 and bad["message"]
    assert client.post(reverse("news:upload_image")).json()["success"] == 0


# ---------- the body ----------


def test_body_is_cleaned_and_rendered_safely(author):
    pic = body_image(author)
    body, errors = services.clean_body(
        {
            "blocks": [
                {
                    "type": "paragraph",
                    "data": {"text": 'Hi <b>bold</b><script>alert(1)</script><a href="javascript:x">x</a>'},
                },
                {"type": "header", "data": {"text": "Title", "level": 1}},
                {
                    "type": "list",
                    "data": {
                        "style": "ordered",
                        "items": [{"content": "one", "items": [{"content": "two", "items": []}]}, "three"],
                    },
                },
                {"type": "quote", "data": {"text": "Box box", "caption": "Engineer"}},
                {"type": "image", "data": {"file": {"url": pic.file.url}, "caption": "Кран <i>и</i> болид"}},
                {"type": "raw", "data": {"html": "<iframe>"}},
                {"type": "paragraph", "data": {"text": "   "}},
                "garbage",
            ]
        }
    )
    assert errors == []
    assert [b["type"] for b in body["blocks"]] == ["paragraph", "header", "list", "quote", "image"]
    assert body["blocks"][1]["data"]["level"] == 2
    html = services.render_body(body)
    assert "<script" not in html and "javascript:" not in html and "<iframe" not in html
    assert "<b>bold</b>" in html and "<ol><li>one<ol><li>two</li></ol></li><li>three</li></ol>" in html
    assert 'alt="Кран и болид"' in html and f'width="{pic.width}"' in html
    assert "<cite>Engineer</cite>" in html
    assert services.body_text(body).startswith("Hi bold")


def test_images_need_a_caption_and_must_be_ours(author):
    pic = body_image(author)
    _, errors = services.clean_body(
        {"blocks": [{"type": "image", "data": {"file": {"url": pic.file.url}, "caption": " "}}]}
    )
    assert errors == ["У каждой картинки в тексте должна быть подпись."]
    body, errors = services.clean_body(
        {
            "blocks": [
                {"type": "image", "data": {"file": {"url": "https://evil.example/x.png"}, "caption": "x"}}
            ]
        }
    )
    assert body["blocks"] == [] and len(errors) == 1


def test_bad_body_shapes_do_not_crash():
    for data in (None, [], {"blocks": "x"}, {"blocks": [{"type": "header", "data": "x"}]}):
        assert services.clean_body(data)[0] == {"blocks": []}
    assert services.render_body({}) == ""


def test_slugs_are_latin_and_unique(author):
    assert services.unique_slug("Болид уехал на кране!") == "bolid-uehal-na-krane"
    Article.objects.create(title="x", slug="bolid-uehal-na-krane", author=author)
    assert services.unique_slug("Болид уехал на кране") == "bolid-uehal-na-krane-2"
    assert services.unique_slug("!!!") == "article"


# ---------- writing through the site ----------


def editor_post(client, url, **fields):
    data = {
        "title": "Новая статья",
        "lead": "Короткий лид.",
        "lang": "ru",
        "stamp": "satire",
        "cover_alt": "Машина",
        "body": json.dumps({"blocks": [{"type": "paragraph", "data": {"text": "Абзац."}}]}),
        "action": "save",
    }
    data.update(fields)
    return client.post(url, data)


def test_reader_cannot_open_the_editor(client, reader):
    client.force_login(reader)
    assert client.get(reverse("news:write")).status_code == 403
    assert client.get(reverse("news:mine")).status_code == 403


def test_author_writes_previews_and_publishes_with_pictures(client, author, reader):
    """The stage criterion: an author publishes an article with pictures, a reader comments."""
    client.force_login(author)
    assert client.get(reverse("news:write")).status_code == 200
    pic = client.post(reverse("news:upload_image"), {"image": picture(1400, 900)}).json()["file"]
    body = {
        "blocks": [
            {"type": "paragraph", "data": {"text": "Первый абзац."}},
            {"type": "image", "data": {"file": pic, "caption": "Подпись к фото"}},
        ]
    }
    response = editor_post(
        client,
        reverse("news:write"),
        body=json.dumps(body),
        cover=picture(2000, 1500),
        crop_x=0,
        crop_y=0,
        crop_w=2000,
        crop_h=1125,
        action="preview",
    )
    article = Article.objects.get()
    assert response["Location"] == article.get_absolute_url()
    assert article.status == Article.Status.DRAFT and article.author == author
    assert article.has_cover and article.cover_w == 1600

    preview = client.get(article.get_absolute_url())
    assert "Предпросмотр" in preview.content.decode()
    client.force_login(reader)
    assert client.get(article.get_absolute_url()).status_code == 404  # drafts are invisible to readers

    client.force_login(author)
    editor_post(client, reverse("news:edit", args=[article.slug]), body=json.dumps(body), action="publish")
    article.refresh_from_db()
    assert article.status == Article.Status.PUBLISHED and article.published_at

    client.force_login(reader)
    page = client.get(article.get_absolute_url()).content.decode()
    assert 'alt="Подпись к фото"' in page and "<figcaption>Подпись к фото</figcaption>" in page
    response = client.post(
        reverse("news:comment_create", args=[article.slug]),
        {"text": "Отличная статья!"},
        HTTP_HX_REQUEST="true",
    )
    assert response.status_code == 200 and "Отличная статья!" in response.content.decode()
    assert Comment.objects.get().author == reader
    assert article.slug in client.get(reverse("news:list")).content.decode()


def test_publish_refuses_an_incomplete_article(client, author):
    client.force_login(author)
    response = editor_post(client, reverse("news:write"), lead="", action="publish")
    article = Article.objects.get()
    assert article.status == Article.Status.DRAFT  # saved, but not out
    assert response["Location"] == reverse("news:edit", args=[article.slug])
    page = client.get(response["Location"]).content.decode()
    assert "Нужен лид" in page and "Нужна обложка" in page


def test_missing_caption_blocks_saving(client, author):
    client.force_login(author)
    pic = body_image(author)
    body = {"blocks": [{"type": "image", "data": {"file": {"url": pic.file.url}, "caption": ""}}]}
    response = editor_post(client, reverse("news:write"), body=json.dumps(body))
    assert response.status_code == 200 and "подпись" in response.content.decode()
    assert not Article.objects.exists()


def test_bad_cover_is_reported_on_the_form(client, author):
    client.force_login(author)
    response = editor_post(client, reverse("news:write"), cover=SimpleUploadedFile("x.jpg", b"nope"))
    assert response.status_code == 200 and not Article.objects.exists()
    assert "не картинка" in response.content.decode()


def test_schedule_then_publish_due(client, author):
    client.force_login(author)
    article = ready_article(author)
    when = timezone.now() + timedelta(hours=2)
    url = reverse("news:edit", args=[article.slug])
    past = editor_post(
        client, url, action="schedule", publish_at=(timezone.now() - timedelta(hours=1)).isoformat()
    )
    assert past.status_code == 200 and "в будущем" in past.content.decode()
    editor_post(client, url, action="schedule", publish_at=when.isoformat())
    article.refresh_from_db()
    assert article.status == Article.Status.SCHEDULED
    assert not Article.objects.public().exists()
    assert services.publish_due(when - timedelta(minutes=1)) == 0
    assert (
        Article.objects.public(when + timedelta(seconds=1)).count() == 1
    )  # visible on time even without the worker
    assert services.publish_due(when + timedelta(minutes=1)) == 1
    article.refresh_from_db()
    assert article.status == Article.Status.PUBLISHED and article.published_at == when


def test_schedule_without_time_and_unschedule(client, author):
    client.force_login(author)
    article = ready_article(author)
    url = reverse("news:edit", args=[article.slug])
    assert "Укажите дату" in editor_post(client, url, action="schedule").content.decode()
    services.schedule(article, timezone.now() + timedelta(days=1))
    editor_post(client, url, action="draft")
    article.refresh_from_db()
    assert article.status == Article.Status.DRAFT and article.published_at is None
    with pytest.raises(ValidationError):
        services.schedule(article, timezone.now() - timedelta(minutes=1))


def test_archive_is_delete_for_authors(client, author, reader):
    article = published(author)
    client.force_login(reader)
    assert client.post(reverse("news:archive", args=[article.slug])).status_code == 403
    client.force_login(author)
    client.post(reverse("news:archive", args=[article.slug]))
    article.refresh_from_db()
    assert article.status == Article.Status.ARCHIVED
    client.force_login(reader)
    assert client.get(article.get_absolute_url()).status_code == 404
    client.force_login(author)
    editor_post(client, reverse("news:edit", args=[article.slug]), action="publish")
    article.refresh_from_db()
    assert article.status == Article.Status.PUBLISHED


def test_only_own_articles_unless_admin(client, author, admin_user, roles):
    other = make_user("other", AUTHOR)
    article = published(other)
    client.force_login(author)
    assert client.get(reverse("news:edit", args=[article.slug])).status_code == 403
    assert article.title not in client.get(reverse("news:mine")).content.decode()
    client.force_login(admin_user)
    assert client.get(reverse("news:edit", args=[article.slug])).status_code == 200
    assert article.title in client.get(reverse("news:mine") + "?all=1").content.decode()


def test_editing_a_published_article_keeps_it_out(client, author):
    article = published(author)
    client.force_login(author)
    editor_post(client, reverse("news:edit", args=[article.slug]), title="Новый заголовок", action="save")
    article.refresh_from_db()
    assert article.title == "Новый заголовок" and article.status == Article.Status.PUBLISHED
    assert article.slug == "bolid"  # links do not break


def test_tags_link_to_driver_and_team_pages(client, author):
    from f1data.models import Driver, Team

    team = Team.objects.create(api_id="haas", name="Haas F1 Team", color="#b6babd")
    driver = Driver.objects.create(api_id="bearman", given_name="Oliver", family_name="Bearman", code="BEA")
    article = published(author)
    article.teams.add(team)
    article.drivers.add(driver)
    html = client.get(article.get_absolute_url()).content.decode()
    assert (
        reverse("standings:team", args=["haas"]) in html
        and reverse("standings:driver", args=["bearman"]) in html
    )


def test_news_list_filters_by_language(client, author):
    published(author, title="Русская", slug="ru-one")
    published(author, title="English one", slug="en-one", lang="en")
    assert "English one" not in client.get(reverse("news:list") + "?lang=ru").content.decode()
    assert "English one" in client.get(reverse("news:list")).content.decode()


def test_empty_news_list(client, db):
    assert "Новостей пока нет" in client.get(reverse("news:list")).content.decode()


# ---------- comments ----------


def test_anonymous_cannot_comment(client, author):
    article = published(author)
    assert "Войти и прокомментировать" in client.get(article.get_absolute_url()).content.decode()
    response = client.post(reverse("news:comment_create", args=[article.slug]), {"text": "hi"})
    assert response.status_code == 302 and not Comment.objects.exists()


def test_comment_rate_limit(client, reader, author):
    article = published(author)
    client.force_login(reader)
    url = reverse("news:comment_create", args=[article.slug])
    client.post(url, {"text": "Первый"}, HTTP_HX_REQUEST="true")
    second = client.post(url, {"text": "Второй"}, HTTP_HX_REQUEST="true").content.decode()
    assert "Слишком быстро" in second and Comment.objects.count() == 1
    Comment.objects.update(created_at=timezone.now() - timedelta(minutes=5))
    assert "Пустой" not in client.post(url, {"text": "   "}, HTTP_HX_REQUEST="true").content.decode().lower()
    assert Comment.objects.count() == 1


def test_comment_hourly_cap(reader, author, settings):
    article = published(author)
    settings.NEWS_COMMENTS_PER_HOUR = 2
    for _ in range(2):
        c = Comment.objects.create(article=article, author=reader, text="x")
        Comment.objects.filter(pk=c.pk).update(created_at=timezone.now() - timedelta(minutes=10))
    assert "Лимит" in services.comment_limit(reader).message


def test_no_comments_on_drafts(client, reader, author):
    article = ready_article(author)
    client.force_login(reader)
    assert client.post(reverse("news:comment_create", args=[article.slug]), {"text": "x"}).status_code == 404


def test_edit_and_delete_own_comment_only(client, reader, author, roles):
    article = published(author)
    mine = Comment.objects.create(article=article, author=reader, text="Моё")
    theirs = Comment.objects.create(article=article, author=make_user("x"), text="Чужое")
    client.force_login(reader)
    assert client.get(reverse("news:comment_edit", args=[theirs.pk])).status_code == 403
    assert client.post(reverse("news:comment_delete", args=[theirs.pk])).status_code == 403
    form = client.get(reverse("news:comment_edit", args=[mine.pk]), HTTP_HX_REQUEST="true")
    assert "<textarea" in form.content.decode()
    assert (
        "<textarea"
        not in client.get(
            reverse("news:comment_edit", args=[mine.pk]) + "?cancel=1", HTTP_HX_REQUEST="true"
        ).content.decode()
    )
    assert client.get(reverse("news:comment_edit", args=[mine.pk])).status_code == 200  # full page without JS
    saved = client.post(
        reverse("news:comment_edit", args=[mine.pk]), {"text": "Исправил"}, HTTP_HX_REQUEST="true"
    )
    assert "Исправил" in saved.content.decode() and "изменён" in saved.content.decode()
    assert (
        "пустой" in client.post(reverse("news:comment_edit", args=[mine.pk]), {"text": " "}).content.decode()
    )
    assert client.post(reverse("news:comment_edit", args=[mine.pk]), {"text": "Без JS"}).status_code == 302
    client.post(reverse("news:comment_delete", args=[mine.pk]), HTTP_HX_REQUEST="true")
    assert not Comment.objects.filter(pk=mine.pk).exists()


def test_admin_hides_any_comment(client, reader, author, admin_user):
    article = published(author)
    comment = Comment.objects.create(article=article, author=reader, text="Спам-спам")
    client.force_login(reader)
    assert client.post(reverse("news:comment_hide", args=[comment.pk])).status_code == 403
    client.force_login(admin_user)
    client.post(reverse("news:comment_hide", args=[comment.pk]), HTTP_HX_REQUEST="true")
    comment.refresh_from_db()
    assert comment.is_hidden
    assert "Спам-спам" in client.get(article.get_absolute_url()).content.decode()  # the admin still sees it
    client.force_login(reader)
    assert "Спам-спам" not in client.get(article.get_absolute_url()).content.decode()
    assert client.get(reverse("news:comment_edit", args=[comment.pk])).status_code == 403  # frozen
    client.force_login(admin_user)
    client.post(reverse("news:comment_delete", args=[comment.pk]))
    assert not Comment.objects.exists()


# ---------- reactions ----------


def test_one_reaction_per_reader_can_change_and_undo(client, reader, author):
    article = published(author)
    client.force_login(reader)
    url = reverse("news:react", args=[article.slug])
    html = client.post(url, {"kind": "ferrari"}, HTTP_HX_REQUEST="true").content.decode()
    assert 'aria-pressed="true"' in html
    client.post(url, {"kind": "dnf"})
    assert reaction_counts(article) == {"box": 0, "ferrari": 0, "dnf": 1, "double": 0}
    client.post(url, {"kind": "dnf"})
    assert not Reaction.objects.exists()
    assert client.post(url, {"kind": "like"}).status_code == 404


def test_anonymous_sees_counts_but_no_buttons(client, author, reader):
    article = published(author)
    Reaction.objects.create(article=article, user=reader, kind="box")
    html = client.get(article.get_absolute_url()).content.decode()
    assert "Box box" in html and 'name="kind"' not in html
    assert client.post(reverse("news:react", args=[article.slug]), {"kind": "box"}).status_code == 302


# ---------- commands ----------


def test_seed_demo_needs_debug(db):
    from django.core.management.base import CommandError

    with pytest.raises(CommandError):
        call_command("seed_demo", stdout=io.StringIO())


def test_seed_demo_creates_users_and_marked_articles(db, settings):
    settings.DEBUG = True
    out = io.StringIO()
    call_command("seed_demo", stdout=out)
    call_command("seed_demo", stdout=out)  # idempotent
    assert Article.objects.filter(is_demo=True, status="published").count() == 14
    assert Article.objects.count() == 14
    assert Article.objects.filter(lang="en").count() == 2
    assert Comment.objects.count() == 2 and Reaction.objects.count() == 2
    assert is_author(User.objects.get(username="author")) and User.objects.get(username="admin").is_superuser
    article = Article.objects.public().first()
    assert article.has_cover and any(b["type"] == "image" for b in article.body["blocks"])
    assert "already there" in out.getvalue()
    Article.objects.filter(lang="en").first().delete()  # a missing one is added back, nothing else
    call_command("seed_demo", stdout=out)
    assert Article.objects.count() == 14 and Comment.objects.count() == 2


def test_publish_scheduled_command(author):
    article = ready_article(author)
    services.schedule(article, timezone.now() + timedelta(seconds=1))
    Article.objects.filter(pk=article.pk).update(published_at=timezone.now() - timedelta(minutes=1))
    out = io.StringIO()
    call_command("publish_scheduled", stdout=out)
    assert "published: 1" in out.getvalue()


def test_admin_add_article_leads_to_the_editor(client, admin_user):
    client.force_login(admin_user)
    response = client.get(reverse("admin:news_article_add"))
    assert response.status_code == 302 and response.url == reverse("news:write")
    article = published(admin_user)
    page = client.get(reverse("admin:news_article_change", args=[article.pk])).content.decode()
    assert "admin-autocomplete" in page  # the author is picked by login, not typed as an id
