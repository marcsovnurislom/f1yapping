"""Demo content for a local run: three users (admin, author, reader) and marked demo articles.

The articles are invented satire built from the homepage samples, with the CC photos from
static/img/concepts (credited in CREDITS.md). They carry is_demo=True and say so on the page.
Runs only with DEBUG=True unless --force; running it again adds only what is missing.
With --force on a public site (DEBUG=False) the demo users get no password at all: the passwords
in the README must never open a real site. Create your own admin with createsuperuser.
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
MIDDLE_EN = (
    "Paddock sources, who asked not to be named because nobody asked them anything, "
    "confirm it was the plan all along.",
    "The team insists everything is going to plan. Nobody has seen the plan yet.",
)
RADIO_EN = (
    ("Race engineer", "Box, box. No, not you. Never mind."),
    ("Driver", "The tyres are gone. So is the rear wing. And my motivation."),
)
INSIDE_PHOTOS = ("zandvoort-c", "zandvoort-h", "barcelona-a", "zandvoort-a")
# more demo stories on top of the homepage samples: the feed needs 12+, and some in English
EXTRA = (
    {
        "title": "Пит-стоп занял 1,8 секунды. Ещё сорок минут искали, куда делся пилот",
        "lead": "Пилот ушёл за кофе, решив, что остановка будет долгой, как обычно.",
        "photo": "zandvoort-c",
        "team": "Пит-лейн",
        "stamp": "satire",
        "lang": "ru",
    },
    {
        "title": "Команда обновила аэродинамику. Теперь машина медленнее, зато красивее",
        "lead": "В пресс-релизе новый пакет назвали «эстетическим шагом вперёд». Секундомер не впечатлился.",
        "photo": "zandvoort-h",
        "team": "Конструкторы",
        "stamp": "satire",
        "lang": "ru",
    },
    {
        "title": "Чемпион F1.5 отпраздновал титул. Мама гордится, остальные не заметили",
        "lead": "Праздничный ужин прошёл в ресторане, где столик бронировали ещё в прошлом сезоне.",
        "photo": "zandvoort-a",
        "team": "F1.5",
        "stamp": "almost",
        "lang": "ru",
    },
    {
        "title": "Team insists the car is fast, it just has not shown it to anyone yet",
        "lead": "The data is very promising, says the team principal, who has also asked to see it.",
        "photo": "barcelona-b",
        "team": "Green Goose",
        "stamp": "satire",
        "lang": "en",
    },
    {
        "title": "Safety car signs a two-year extension, the longest contract on the grid",
        "lead": "Its manager says the deal was easy: it leads more laps than anyone and never crashes.",
        "photo": "silverstone-sc",
        "team": "F1.5",
        "stamp": "almost",
        "lang": "en",
    },
)
# the real team whose car is on the cover photo: a demo tag, so the feed filters have something
PHOTO_TEAMS = {
    "zandvoort-b": "williams",
    "zandvoort-g": "red_bull",
    "zandvoort-d": "mercedes",
    "zandvoort-e": "mclaren",
    "zandvoort-f": "haas",
    "barcelona-b": "audi",
}


TEXT_RU = {
    "radio": "Что говорят по радио",
    "caption": "Так это выглядело с трибуны. Демо-фото, Wikimedia Commons.",
    "list": ("Команда довольна", "Пилот доволен меньше", "Механики просят отпуск"),
    "note": "Это демо-статья: всё выдумано для проверки сайта.",
}
TEXT_EN = {
    "radio": "What the team radio says",
    "caption": "How it looked from the stands. Demo photo, Wikimedia Commons.",
    "list": ("The team is happy", "The driver is less happy", "The mechanics want a holiday"),
    "note": "This is a demo article: everything is made up to try the site.",
}


class Command(BaseCommand):
    help = "Create demo users (admin/author/reader) and demo articles. DEBUG only, unless --force."

    def add_arguments(self, parser):
        parser.add_argument("--force", action="store_true", help="run even with DEBUG=False")

    def handle(self, *args, force=False, **options):
        if not settings.DEBUG and not force:
            raise CommandError("seed_demo is for local runs (DEBUG=True). Use --force if you really mean it.")
        ensure_roles()
        users = self._users(with_passwords=settings.DEBUG)
        made = self._articles(users)
        self.stdout.write(f"    demo articles: {made} new" if made else "    demo articles: already there")

    def _users(self, with_passwords: bool) -> dict[str, User]:
        users = {}
        for username, password, group, superuser in USERS:
            user = User.objects.filter(username=username).first()
            if user is None:
                user = User.objects.create_user(
                    username=username, password=password if with_passwords else None
                )
                if superuser:
                    user.is_superuser = user.is_staff = True
                    user.save(update_fields=["is_superuser", "is_staff"])
                if group:
                    user.groups.add(Group.objects.get(name=group))
                shown = password if with_passwords else "(no password: cannot log in)"
                self.stdout.write(f"    user {username} / {shown}")
            users[username] = user
        return users

    def _articles(self, users: dict[str, User]) -> int:
        """Create the demo articles that are missing (by title). Returns how many were made."""
        sample = concept_context()
        stories = [sample["top"], *sample["stories"], *EXTRA]
        radio = sample["radio"]
        now = timezone.now()
        have = set(Article.objects.filter(is_demo=True).values_list("title", flat=True))
        made = 0
        for i, story in enumerate(stories):
            if story["title"] in have:
                continue
            english = story.get("lang") == "en"
            article = Article.objects.create(
                title=story["title"],
                slug=services.unique_slug(story["title"]),
                lead=story["lead"],
                lang=Article.Lang.EN if english else Article.Lang.RU,
                stamp=Article.Stamp.ALMOST if story["stamp"] == "almost" else Article.Stamp.SATIRE,
                author=users["author"],
                cover_alt=f"Race photo: {story['team']}" if english else f"Фото гонки: {story['team']}",
                is_demo=True,
            )
            with Image.open(PHOTOS / f"{story['photo']}-1600.webp") as photo:
                services.save_cover(article, services.crop_cover(photo.convert("RGB")))
            inside = INSIDE_PHOTOS[i % len(INSIDE_PHOTOS)]
            with open(PHOTOS / f"{inside}-1600.webp", "rb") as fh:
                picture = services.save_body_image(File(fh, name=f"{inside}.webp"), users["author"])
            who, said = (RADIO_EN if english else radio)[i % len(RADIO_EN if english else radio)]
            middle = (MIDDLE_EN if english else MIDDLE)[i % len(MIDDLE_EN if english else MIDDLE)]
            text = TEXT_EN if english else TEXT_RU
            article.body = {
                "blocks": [
                    {"type": "paragraph", "data": {"text": story["lead"]}},
                    {"type": "paragraph", "data": {"text": middle}},
                    {"type": "header", "data": {"text": text["radio"], "level": 2}},
                    {"type": "quote", "data": {"text": said, "caption": who}},
                    {
                        "type": "image",
                        "data": {
                            "file": {
                                "url": picture.file.url,
                                "width": picture.width,
                                "height": picture.height,
                            },
                            "caption": text["caption"],
                        },
                    },
                    {
                        "type": "list",
                        "data": {
                            "style": "unordered",
                            "items": [{"content": item, "items": []} for item in text["list"]],
                        },
                    },
                    {
                        "type": "paragraph",
                        "data": {"text": f"<i>{text['note']}</i>"},
                    },
                ]
            }
            article.save(update_fields=["body"])
            team = Team.objects.filter(api_id=PHOTO_TEAMS.get(story["photo"], "")).first()
            if team:
                article.teams.add(team)
            services.publish(article, now - timedelta(hours=3 * i + 1))
            made += 1
        if not made or Comment.objects.filter(article__is_demo=True).exists():
            return made
        top = Article.objects.filter(is_demo=True).order_by("-published_at").first()
        Comment.objects.create(
            article=top, author=users["reader"], text="Стратегия одной остановки, но на кране. Гениально."
        )
        Comment.objects.create(
            article=top, author=users["author"], text="Спасибо! Кран, кстати, тоже из F1.5."
        )
        Reaction.objects.get_or_create(
            article=top, user=users["reader"], defaults={"kind": Reaction.Kind.DNF}
        )
        Reaction.objects.get_or_create(article=top, user=users["admin"], defaults={"kind": Reaction.Kind.BOX})
        return made
