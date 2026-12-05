"""Content for the three homepage design concepts (DEBUG only, /styleguide/concepts/<name>/).

Teams, drivers, points and headlines are invented samples. Photos are Wikimedia Commons
images under CC licences, credited in static/img/concepts/CREDITS.md and on each page."""

from django.templatetags.static import static

from .styleguide import sample_context

CONCEPTS = {
    "combo": "Сборка",
    "tabloid": "Жёлтая пресса",
    "broadcast": "Прямой эфир",
    "livery": "Ливрея",
}

# Navbar variants for the combo concept (?nav=a|b|c)
NAV_VARIANTS = {"a": "Шапка газеты", "b": "Табло", "c": "Наклейки"}

PHOTO_CREDITS = (
    "Фото: Steffen Prößdorf (CC BY-SA 4.0), Jen Ross (CC BY 2.0), jtstewart (CC BY-SA 2.0), Wikimedia Commons"
)


def _img(name: str, width: int = 1600) -> str:
    return static(f"img/concepts/{name}-{width}.webp")


def _story(title, lead, photo, team, color, stamp="satire", comments=0):
    return {
        "title": title,
        "lead": lead,
        "image": _img(photo),
        "image_small": _img(photo, 800),
        "photo": photo,
        "team": team,
        "team_color": color,
        "stamp": stamp,
        "comments": comments,
        "url": "#",
    }


def concept_context() -> dict:
    base = sample_context()
    top = _story(
        "Болид уехал с трассы на кране. Команда называет это стратегией одной остановки",
        "Машина остановилась на третьем круге, и до конца гонки её никто не обогнал на эвакуаторе. "
        "Руководитель команды доволен: «Мы были самыми быстрыми среди тех, кого везли».",
        "zandvoort-b",
        "Вильямс и Сыновья",
        "#64c4ff",
        comments=412,
    )
    stories = [
        _story(
            "Сейфти-кар снова провёл больше всех кругов во главе. Болельщики F1.5 требуют дать ему очки",
            "Петиция набрала сорок тысяч подписей. FIA ответила, что у машины нет суперлицензии, "
            "зато есть мигалка.",
            "silverstone-sc",
            "F1.5",
            "#ffd60a",
            "almost",
            188,
        ),
        _story(
            "Медицинская машина обогнала половину пелотона на прогреве",
            "Стюарды решили не наказывать: «Это был не обгон, а забота о пилотах».",
            "zandvoort-a",
            "Стюарды",
            "#ff3b2f",
            comments=57,
        ),
        _story(
            "Зелёную ливрею объяснили просто: «Мы чаще всего едем по траве»",
            "Дизайнеры признались, что вдохновлялись гравийными ловушками всего календаря.",
            "barcelona-b",
            "Зелёный Гусь",
            "#229971",
            comments=96,
        ),
        _story(
            "Инженер объяснил, почему машина медленная: «Она так чувствует»",
            "Телеметрия ничего не показала, поэтому команда пригласила психолога для болида.",
            "zandvoort-g",
            "Бык-Энерджи",
            "#3671c6",
            comments=34,
        ),
        _story(
            "Стюарды выписали пять секунд за слишком уверенное выражение лица",
            "Апелляцию отклонили: на повторе пилот действительно улыбался в третьем секторе.",
            "zandvoort-d",
            "Серебряные Стрелы",
            "#27f4d2",
            comments=128,
        ),
        _story(
            "Пилота попросили держать темп. Он держит его уже третий сезон",
            "Темп оказался стабильным: ровно на полсекунды медленнее всех.",
            "zandvoort-e",
            "Папайя Моторс",
            "#ff8000",
            "almost",
            71,
        ),
        _story(
            "Команда из F1.5 случайно попала на подиум и не знает, куда девать шампанское",
            "В моторхоуме нашлись только кружки для чая. Праздновали тихо, чтобы никто не заметил.",
            "zandvoort-f",
            "Хаас-а-Лаваш",
            "#b6babd",
            comments=203,
        ),
        _story(
            "В паддоке открыли курсы обгонов в Монако. Пришло ноль человек",
            "Организаторы считают это успехом: результат совпал с реальной статистикой.",
            "barcelona-a",
            "Паддок",
            "#ff87bc",
            comments=9,
        ),
    ]
    return {
        **base,
        "concepts": CONCEPTS,
        "photo_credits": PHOTO_CREDITS,
        "top": top,
        "stories": stories,
        "halftone_medical": static("img/concepts/zandvoort-a-halftone.png"),
        "halftone_sc": static("img/concepts/silverstone-sc-halftone.png"),
        "radio": [
            ("Апексов", "Шины умерли."),
            ("Инженер", "Принимаем соболезнования."),
            ("Питстопов", "Какой у нас план Б?"),
            ("Пит-уолл", "Мы проверяем."),
            ("Кербов", "Кто-нибудь видел мою переднюю антикрылку?"),
            ("Пит-уолл", "Боксы, боксы. Нет, стой. Да, боксы."),
        ],
        "nav_items": [
            {"label": "Главная", "active": True},
            {"label": "Новости"},
            {"label": "Таблица F1"},
            {"label": "Таблица F1.5", "f15": True},
            {"label": "Расписание"},
            {"label": "Лаборатория F1.X"},
            {"label": "Прогнозы"},
        ],
        "briefs": [
            {"title": t, "lead": lead, "url": "#", "comments": c}
            for t, lead, c in [
                (
                    "Пит-стоп длился 2,1 секунды. Механик успел ещё и протереть зеркала",
                    "Пилот пожаловался, что теперь видит соперников сзади и это его расстраивает.",
                    64,
                ),
                (
                    "Новое правило: побеждает тот, кто дольше объясняет, почему не виноват",
                    "Первые тесты прошли успешно: брифинг пилотов закончился через шесть часов.",
                    151,
                ),
            ]
        ],
        "sponsors": [
            "Шиномонтаж у Палыча",
            "Энергетик «Лось»",
            "Банк «Отрыв»",
            "Кафе «Шикана»",
            "ДРС-такси",
            "Страхование от пит-стопов",
        ],
    }
