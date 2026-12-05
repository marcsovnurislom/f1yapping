"""Sample content for /styleguide/ (DEBUG only).

Everything here is invented and labelled as a sample on the page: fictional teams,
fictional drivers, fictional points. Real F1 data only ever comes from Jolpica (stage 2)."""

from datetime import timedelta

from django.templatetags.static import static
from django.utils import timezone

TEAMS = [
    {"id": "parmesan", "name": "Скудерия Пармезан", "color": "#e8002d"},
    {"id": "papaya", "name": "Папайя Моторс", "color": "#ff8000"},
    {"id": "bull", "name": "Бык-Энерджи", "color": "#3671c6"},
    {"id": "arrows", "name": "Серебряные Стрелы", "color": "#27f4d2"},
    {"id": "baguette", "name": "Альпийский Багет", "color": "#ff87bc"},
    {"id": "goose", "name": "Зелёный Гусь", "color": "#229971"},
    {"id": "sons", "name": "Вильямс и Сыновья", "color": "#64c4ff"},
    {"id": "lavash", "name": "Хаас-а-Лаваш", "color": "#b6babd"},
]
_T = {t["id"]: t for t in TEAMS}

# (first, last, team, points, wins, delta)
_DRIVERS = [
    ("Борис", "Апексов", "arrows", 412, 9, 0),
    ("Глеб", "Питстопов", "parmesan", 371, 5, 1),
    ("Арсений", "Кербов", "papaya", 368, 4, -1),
    ("Денис", "Дээрэсов", "bull", 297, 3, 2),
    ("Олег", "Слипстримов", "arrows", 280, 1, 0),
    ("Пётр", "Грейнингов", "parmesan", 254, 0, -2),
    ("Ян", "Андеркатов", "papaya", 241, 1, 0),
    ("Лев", "Оверкатов", "bull", 133, 0, 3),
    ("Марк", "Боксбоксов", "baguette", 88, 0, -1),
    ("Тимур", "Диффузоров", "goose", 61, 0, None),
]
# F1.5 = same idea without the top-4 teams, points re-awarded among the rest
_DRIVERS_F15 = [
    ("Марк", "Боксбоксов", "baguette", 318, 7, 1),
    ("Тимур", "Диффузоров", "goose", 290, 5, -1),
    ("Карл", "Понтонов", "sons", 244, 3, 0),
    ("Эмиль", "Шиканов", "lavash", 201, 2, 2),
]


def _driver_rows(data):
    return [
        {
            "pos": i,
            "first_name": first,
            "name": last,
            "team": _T[team]["name"],
            "team_color": _T[team]["color"],
            "points": pts,
            "wins": wins,
            "delta": delta,
            "url": "#",
        }
        for i, (first, last, team, pts, wins, delta) in enumerate(data, 1)
    ]


def _team_rows(data):
    return [
        {"pos": i, "name": _T[t]["name"], "team_color": _T[t]["color"], "points": p, "url": "#"}
        for i, (t, p) in enumerate(data, 1)
    ]


def sample_context() -> dict:
    now = timezone.now()
    img = [static(f"img/styleguide/sample-{i}.svg") for i in range(1, 7)]
    titles = [
        (
            "Скудерия Пармезан доверила выбор шин голосованию в комментариях",
            "parmesan",
            "satire",
            "Команда называет это демократией на пит-уолле. Пилоты — поводом не читать комментарии.",
        ),
        (
            "Инженер объяснил, почему машина медленная: «Она так чувствует»",
            "bull",
            "satire",
            "Телеметрия ничего не показала, поэтому команда пригласила психолога для болида.",
        ),
        (
            "Команда из F1.5 случайно попала на подиум и не знает, куда девать шампанское",
            "goose",
            "almost",
            "В моторхоуме нашлись только кружки для чая. Праздновали тихо, чтобы никто не заметил.",
        ),
        (
            "Стюарды выписали 5 секунд штрафа за слишком уверенное выражение лица",
            "papaya",
            "satire",
            "Апелляция отклонена: на повторе пилот действительно улыбался в третьем секторе.",
        ),
        (
            "В паддоке открыли курсы «Как обгонять в Монако». Пришло ноль человек",
            "arrows",
            "satire",
            "Организаторы считают это успехом: результат совпал с реальной статистикой обгонов.",
        ),
        (
            "Пилот попросил по радио «потише» — инженер перешёл на азбуку Морзе",
            "sons",
            "almost",
            "Сообщение «держи темп» теперь звучит девять секунд и стоит команде позиции на круге.",
        ),
    ]
    authors = ["Редакция", "Гость паддока", "Стажёр"]
    articles = [
        {
            "title": title,
            "lead": lead,
            "url": "#",
            "image": img[i],
            "kicker": _T[team]["name"],
            "team_color": _T[team]["color"],
            "published": now - timedelta(hours=5 * i + 2),
            "author": authors[i % len(authors)],
            "stamp": stamp,
            "lang": "ru",
            "comments": [128, 34, 0, 57, 9, 211][i],
        }
        for i, (title, team, stamp, lead) in enumerate(titles)
    ]
    session_start = (now + timedelta(days=2, hours=5, minutes=17)).replace(second=0, microsecond=0)
    event_base = {
        "round": 23,
        "name": "Гран-при Образца",
        "start": session_start - timedelta(days=1),
        "end": session_start + timedelta(days=1),
        "session_start": session_start,
        "url": "#",
    }
    return {
        "teams": TEAMS,
        "drivers": _driver_rows(_DRIVERS),
        "drivers_top4": _driver_rows(_DRIVERS[:4]),
        "drivers_f15": _driver_rows(_DRIVERS_F15),
        "teams_top4": _team_rows([("arrows", 692), ("parmesan", 625), ("papaya", 609), ("bull", 430)]),
        "teams_f15": _team_rows([("baguette", 512), ("goose", 471), ("sons", 333), ("lavash", 280)]),
        "leader_points": _DRIVERS[0][3],
        "articles": articles,
        "ticker_items": [{"title": a["title"], "url": "#"} for a in articles],
        "event_upcoming": {**event_base, "state": "upcoming", "session": "Квалификация"},
        "event_live": {**event_base, "state": "live", "session": "Гонка"},
        "event_offseason": {"state": "offseason"},
        "palette": [
            ("asphalt", "#0D0D0F", "Фон страницы"),
            ("tarmac", "#17171B", "Поверхности, карточки"),
            ("pitlane", "#1F1F25", "Приподнятые поверхности, hover"),
            ("line", "#2A2A31", "Разделители"),
            ("muted", "#9A9AA5", "Вторичный текст"),
            ("chalk", "#F5F4F0", "Основной текст на тёмном"),
            ("paper", "#F3EFE6", "Газетная бумага — статьи"),
            ("ink", "#121214", "Текст на бумаге"),
            ("flag", "#FF3B2F", "Главный акцент, «срочно»"),
            ("sc", "#FFD60A", "Всё про F1.5 (safety car)"),
            ("purple", "#B36BFF", "Лидер / рекорд — экономно"),
            ("green", "#2BD96B", "Рост, позиции вверх"),
        ],
    }
