"""Demo content for a local run: three users (admin, author, reader) and marked demo articles.

The articles are invented satire built from the homepage samples, with the CC photos from
static/img/concepts (credited in CREDITS.md). They carry is_demo=True and say so on the page.
Runs only with DEBUG=True unless --force; running it again adds nothing.
"""

from datetime import timedelta

from django.conf import settings
from django.contrib.auth.models import Group
from django.core.files import File
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone
from PIL import Image

from accounts.models import User
from accounts.roles import ADMIN, AUTHOR, ensure_roles
from core.concepts import concept_context
from f1data.models import Team
from news import services
from news.models import Article, Comment, Reaction

PHOTOS = settings.BASE_DIR / "static" / "img" / "concepts"

USERS = (
    # username, password, group, superuser
    ("admin", "f1yapping-admin", ADMIN, True),
    ("author", "f1yapping-author", AUTHOR, False),
    ("reader", "f1yapping-reader", None, False),
)

MIDDLE = (
    "Источники в паддоке, пожелавшие остаться анонимными, потому что их никто не спрашивал, "
    "подтверждают: так и задумывалось с самого начала.",
    "В команде уверяют, что всё идёт по плану. План, правда, пока никто не видел.",
    "Болельщики на трибунах отреагировали сдержанно: кто-то аплодировал, кто-то пошёл за хот-догом.",
)
INSIDE_PHOTOS = ("zandvoort-c", "zandvoort-h", "barcelona-a", "zandvoort-a")
# the real team whose car is on the cover photo: a demo tag, so the feed filters have something
PHOTO_TEAMS = {
    "zandvoort-b": "williams",
    "zandvoort-g": "red_bull",
    "zandvoort-d": "mercedes",
    "zandvoort-e": "mclaren",
    "zandvoort-f": "haas",
    "barcelona-b": "audi",
}


class Command(BaseCommand):
    help = "Create demo users (admin/author/reader) and demo articles. DEBUG only, unless --force."

    def add_arguments(self, parser):
        parser.add_argument("--force", action="store_true", help="run even with DEBUG=False")

    def handle(self, *args, force=False, **options):
        if not settings.DEBUG and not force:
            raise CommandError("seed_demo is for local runs (DEBUG=True). Use --force if you really mean it.")
        ensure_roles()
        users = self._users()
        if Article.objects.filter(is_demo=True).exists():
            self.stdout.write("    demo articles: already there")
            return
        self._articles(users)

    def _users(self) -> dict[str, User]:
        users = {}
        for username, password, group, superuser in USERS:
            user = User.objects.filter(username=username).first()
            if user is None:
                user = User.objects.create_user(username=username, password=password)
                if superuser:
                    user.is_superuser = user.is_staff = True
                    user.save(update_fields=["is_superuser", "is_staff"])
                if group:
                    user.groups.add(Group.objects.get(name=group))
                self.stdout.write(f"    user {username} / {password}")
            users[username] = user
        return users

    def _articles(self, users: dict[str, User]) -> None:
        sample = concept_context()
        stories = [sample["top"], *sample["stories"]]
        radio = sample["radio"]
        now = timezone.now()
        for i, story in enumerate(stories):
            article = Article.objects.create(
                title=story["title"],
                slug=services.unique_slug(story["title"]),
                lead=story["lead"],
                lang=Article.Lang.RU,
                stamp=Article.Stamp.ALMOST if story["stamp"] == "almost" else Article.Stamp.SATIRE,
                author=users["author"],
                cover_alt=f"Фото гонки: {story['team']}",
                is_demo=True,
            )
            with Image.open(PHOTOS / f"{story['photo']}-1600.webp") as photo:
                services.save_cover(article, services.crop_cover(photo.convert("RGB")))
            inside = INSIDE_PHOTOS[i % len(INSIDE_PHOTOS)]
            with open(PHOTOS / f"{inside}-1600.webp", "rb") as fh:
                picture = services.save_body_image(File(fh, name=f"{inside}.webp"), users["author"])
            who, said = radio[i % len(radio)]
            article.body = {
                "blocks": [
                    {"type": "paragraph", "data": {"text": story["lead"]}},
                    {"type": "paragraph", "data": {"text": MIDDLE[i % len(MIDDLE)]}},
                    {"type": "header", "data": {"text": "Что говорят по радио", "level": 2}},
                    {"type": "quote", "data": {"text": said, "caption": who}},
                    {
                        "type": "image",
                        "data": {
                            "file": {
                                "url": picture.file.url,
                                "width": picture.width,
                                "height": picture.height,
                            },
                            "caption": "Так это выглядело с трибуны. Демо-фото, Wikimedia Commons.",
                        },
                    },
                    {
                        "type": "list",
                        "data": {
                            "style": "unordered",
                            "items": [
                                {"content": "Команда довольна", "items": []},
                                {"content": "Пилот доволен меньше", "items": []},
                                {"content": "Механики просят отпуск", "items": []},
                            ],
                        },
                    },
                    {
                        "type": "paragraph",
                        "data": {"text": "<i>Это демо-статья: всё выдумано для проверки сайта.</i>"},
                    },
                ]
            }
            article.save(update_fields=["body"])
            team = Team.objects.filter(api_id=PHOTO_TEAMS.get(story["photo"], "")).first()
            if team:
                article.teams.add(team)
            services.publish(article, now - timedelta(hours=3 * i + 1))
        top = Article.objects.filter(is_demo=True).order_by("-published_at").first()
        Comment.objects.create(
            article=top, author=users["reader"], text="Стратегия одной остановки, но на кране. Гениально."
        )
        Comment.objects.create(
            article=top, author=users["author"], text="Спасибо! Кран, кстати, тоже из F1.5."
        )
        Reaction.objects.create(article=top, user=users["reader"], kind=Reaction.Kind.DNF)
        Reaction.objects.create(article=top, user=users["admin"], kind=Reaction.Kind.BOX)
        self.stdout.write(f"    demo articles: {len(stories)}")
