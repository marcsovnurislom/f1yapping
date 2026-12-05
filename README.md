# F(1Y)apping

Сатирический новостной сайт про Формулу 1, живые данные чемпионата и «чемпионат остальных» **F1.5**.
Django 5.2 LTS · Tailwind CSS 4 (standalone CLI, без Node) · HTMX · Alpine.js.

> Сатира. Не связано с Formula 1, FOM или FIA.

## Запуск для друзей (без настройки)

**Вариант 1 — ничего не ставить, прямо в браузере.**
[![Open in GitHub Codespaces](https://github.com/codespaces/badge.svg)](https://codespaces.new/marcsovnurislom/f1yapping)
Нажмите кнопку, подождите 2–3 минуты: GitHub сам поставит всё и откроет сайт во вкладке
(если не открылся — вкладка «Ports», порт 8000). Бесплатно в пределах лимита GitHub.

**Вариант 2 — у себя на компьютере.** Нужен только Python 3.12+ (https://www.python.org/downloads/,
на Windows при установке отметьте «Add python.exe to PATH»).

```bash
git clone https://github.com/marcsovnurislom/f1yapping.git
cd f1yapping
start.bat          # Windows: или просто двойной клик по start.bat
./start.sh         # macOS / Linux
```

Скрипт сам создаст `.venv`, поставит пакеты, базу SQLite, загрузит данные сезона F1 из файлов
в репозитории (`fixtures/jolpica`, интернет к API не нужен) и откроет http://127.0.0.1:8000/.
Повторный запуск — тот же `start.bat`, он быстрый. Остановить — Ctrl+C.
CSS уже собран и лежит в репозитории, Tailwind скачивать не нужно.

При локальном запуске создаются демо-пользователи (только при `DEBUG=True`):

| Логин | Пароль | Роль |
|---|---|---|
| `admin` | `f1yapping-admin` | Админ (и `/ru/admin/`) |
| `author` | `f1yapping-author` | Автор: пишет статьи |
| `reader` | `f1yapping-reader` | Читатель: комментарии и реакции |

и 14 демо-статей с пометкой «Демо» (12 на русском, 2 на английском).
Всё работает без интернета: данные сезона, шрифты и библиотеки лежат в репозитории.

## Быстрый старт для разработки (Windows, Git Bash)

```bash
python -m venv .venv
.venv/Scripts/pip install -r requirements-dev.txt
cp .env.example .env                       # по умолчанию SQLite, ничего ставить не нужно
.venv/Scripts/python manage.py migrate
.venv/Scripts/python manage.py compile_translations
.venv/Scripts/python manage.py tailwind build   # при первом запуске скачает Tailwind CLI
.venv/Scripts/python manage.py runserver
```

Откройте http://127.0.0.1:8000/ — вас перенаправит на `/ru/`. Переключатель RU/EN в шапке.

Для работы над вёрсткой удобнее `manage.py tailwind runserver`: он сразу пересобирает CSS при изменении шаблонов.

## Дизайн-система

- `/ru/styleguide/` — все компоненты сайта на одной странице (только при `DEBUG=True`).
- `/ru/styleguide/devices/?path=/ru/` — любая страница сайта в рамках телефона (390px) и планшета (768px).
- Токены (цвета, шрифты) — `assets/css/source.css`, блок `@theme`. Компоненты — `templates/components/`.
- Новые страницы собираются только из компонентов. Правила и запреты — в `PROMPT_dlya_AI.md`, раздел 6.
- Debug-toolbar в dev свёрнут; выключить совсем: `DEBUG_TOOLBAR=0` в `.env`.

На macOS/Linux вместо `.venv/Scripts/` пишите `.venv/bin/`.

## Данные F1 (Jolpica)

Сайт никогда не ходит в API из запроса пользователя: данные кладёт в базу sync-worker.

```bash
python manage.py sync_f1 2026 --from-snapshot   # сезон из офлайн-снимка fixtures/jolpica/2026 (без интернета)
python manage.py sync_f1                        # из API: первый раз целиком, дальше только новые этапы
python manage.py sync_f1 2026 --full            # перечитать весь сезон из API
python manage.py dump_f1_snapshot 2026          # обновить офлайн-снимок (~60 запросов)
python manage.py run_scheduler                  # локальный планировщик: 15 мин в гоночный уикенд, иначе 6 ч
```

Повторный запуск ничего не дублирует (в выводе `created 0, updated 0`). Каждый запуск пишется в
журнал синхронизации, цвета команд и настройки F1.5 правятся в админке (`/ru/admin/` → «Данные F1»).

## Лаборатория F1.X и динамика

- `/ru/lab/` — свой чемпионат: клик по команде убирает её из каждой гонки и спринта (или
  возвращает), таблица пересчитывается сразу (HTMX). Пресеты: F1, F1.5, «Без топ-6»,
  «Только середина» (без трёх первых и трёх последних в Кубке конструкторов).
- Мир задаётся ссылкой: `/ru/lab/?exclude=mercedes,ferrari` открывает тот же расчёт. У ссылки
  своя картинка для соцсетей (`/ru/lab/og.png?exclude=…`, рисуется на сервере, кэшируется до
  следующей синхронизации).
- Вкладка «Динамика» в таблицах F1, F1.5 и в лаборатории: места или очки после каждого этапа
  (D3, библиотека грузится только вместе с графиком). Наведение подсвечивает линию, клик закрепляет;
  на телефоне график листается вбок, имена остаются слева.

## Прогнозы

- `/ru/predict/` — купон на ближайший этап: P1, P2, P3 гонки и победитель F1.5. Только для
  вошедших; один прогноз на этап, править можно до старта квалификации (проверяется на сервере).
  Чужие прогнозы видны только после закрытия приёма.
- Очки: точное место +5, пилот на подиуме, но не на своём месте +2, победитель F1.5 +3
  (максимум 18). Кто не участвует в F1.5, считается по Кубку конструкторов **до** этапа.
- Подсчёт автоматический: после каждой синхронизации (`sync_f1`, `run_scheduler`) пересчитываются
  прогнозы обновлённых этапов. Сбой подсчёта не ломает синхронизацию.
- Таблица сезона `/ru/predict/table/`, этап `/ru/predict/2026/22/`, профиль `/ru/predict/u/<логин>/`.
  При равенстве очков выше больше точных мест, затем больше угаданных F1.5.
- Локально `quickstart` добавляет демо-прогнозы пользователей admin/author/reader на последние
  четыре этапа (`manage.py seed_predictions`, только при DEBUG).

## Аккаунты и новости

- Вход и регистрация: `/ru/accounts/login/`, `/ru/accounts/signup/` (логин + пароль, без почты).
  5 неверных паролей подряд для логина с одного адреса = пауза на час (`django-axes`).
- Роли — группы Django: **Reader** (все новые), **Author**, **Admin**. Роль выдаётся в админке
  (пользователь → группы). Группы и права создаются сами после `migrate`.
- Новая статья: `/ru/news/write/`, свои статьи: `/ru/news/mine/`. Редактор — Editor.js, обложка
  режется в 16:9 через Cropper.js (сервер проверяет и режет ещё раз, сохраняет WebP 1600/800/400).
  У каждой картинки в тексте обязательна подпись: она же `alt`.
- Статусы: черновик → предпросмотр → опубликована; черновик → запланирована → опубликована;
  «Удалить» = в архив. Физически удаляет только админ (в админке).
- Запланированные статьи видны читателям точно в срок, даже без воркера; `run_scheduler`
  (или `manage.py publish_scheduled` по крону) переводит их в статус «опубликована».
- Главная собирается из статей: самая свежая сверху, следующие шесть в сетке, бегущая строка «Срочно»,
  комментарии читателей в блоке «Перехвачено по радио», «Популярное за неделю» (одно прочтение
  на сессию, автор и админ не считаются), четыре мини-таблицы.
- Лента `/ru/news/`: 12 на страницу, «Загрузить ещё» через HTMX (без JS — обычные страницы),
  фильтры по языку, команде и пилоту. Поиск `/ru/news/search/?q=`: на PostgreSQL — полнотекстовый
  с ранжированием, на SQLite — по словам. Профиль автора `/ru/authors/<логин>/`.
- Библиотеки фронта лежат в `static/vendor/` (версии — `static/vendor/VERSIONS.md`), ничего не качается из CDN.

## SEO, RSS, Telegram, ошибки

- У каждой страницы свой `<title>` и описание; из них сами собираются карточки Open Graph и Twitter.
  Есть canonical, hreflang (ru, en, x-default), `/sitemap.xml` (обе языковые версии) и `/robots.txt`
  (служебные разделы закрыты). Служебные страницы помечены `noindex`.
- У статьи карточка `og:type=article` с обложкой и разметка schema.org `NewsArticle` (JSON-LD).
- RSS: `/ru/news/rss/` и `/en/news/rss/`, 30 последних статей с обложками.
- Страницы 404, 403 и 500 в стиле сайта. Проверить локально: `DEBUG=False` и любой несуществующий адрес.
- Автопостинг в Telegram: задайте `SITE_URL`, `TELEGRAM_BOT_TOKEN` и `TELEGRAM_CHAT_ID`, бот должен
  быть админом канала. Каждая опубликованная статья (кроме демо) встаёт в очередь, `run_scheduler`
  (или `manage.py telegram_post` по крону) отправляет её. При ошибке будет до 5 попыток; очередь и
  кнопка «Отправить ещё раз» в админке («Посты в Telegram»). Без этих переменных ничего не отправляется.
- Скорость: в проде CSS встраивается в страницу (`INLINE_CSS`, по умолчанию включено в
  `config.settings.prod`), HTML сжимается gzip, нижние блоки главной отрисовываются по мере прокрутки.
  Шрифты урезаны скриптом `scripts/subset_fonts.py` (нужны `fonttools` и `brotli`; запускать после
  замены шрифта).
- `SERVE_MEDIA=True` позволяет Django раздавать загрузки при `DEBUG=False`. Это нужно для одного
  сервера без объектного хранилища.

## Деплой

Бесплатно на Render + Neon + Cloudflare R2 + GitHub Actions: пошаговая инструкция в [DEPLOY.md](DEPLOY.md).
Файлы: `Dockerfile`, `render.yaml`, `scripts/start-web.sh`, `.github/workflows/cron.yml`,
`docker-compose.prod.yml` (свой сервер с доменом). Зависимости прода: `requirements-prod.txt`.

## PostgreSQL (целевая база)

Нужен Docker. Затем:

```bash
docker compose up -d
# в .env раскомментируйте строку DATABASE_URL=postgres://…
.venv/Scripts/python manage.py migrate
```

SQLite подходит для старта. Postgres понадобится для полнотекстового поиска (этап 6) и используется в CI и в проде.

## Проверки

```bash
.venv/Scripts/ruff check . && .venv/Scripts/ruff format --check .
.venv/Scripts/pytest --cov=.
```

Те же проверки (плюс контроль забытых миграций) запускает GitHub Actions на каждый push — на PostgreSQL 16.

## Переводы

Язык исходных строк — русский, английский перевод лежит в `locale/en/LC_MESSAGES/django.po`.
После правки `.po` выполните `manage.py compile_translations`: это аналог `compilemessages` на чистом Python, GNU gettext не нужен.
Чтобы автоматически собирать новые строки, нужен GNU gettext. На Linux и в CI он есть; на Windows подойдёт портативная сборка (https://github.com/mlocati/gettext-iconv-windows) — распакуйте и добавьте `bin` в PATH:

```bash
export PATH="$HOME/tools/gettext/bin:$PATH"
.venv/Scripts/python manage.py makemessages -l en --no-obsolete --ignore=.venv --ignore=static --ignore=staticfiles --ignore="core/templates/core/styleguide*.html"
```

## Структура

```
config/settings/   base.py (общие, всё из env), dev.py, test.py, prod.py
core/              макет, главная, контекст-процессоры, команды управления
accounts/          кастомная модель User (вход по логину и паролю)
templates/         base.html, partials/ (шапка, футер, логотип), components/ (плашки, таблицы, карточки…), django/forms/ (вид полей форм)
assets/css/        исходник Tailwind (вне static/, чтобы collectstatic его не трогал)
static/            собранный CSS, fonts/ (self-hosted, OFL), js/site.js (отсчёт, местное время), vendor/ (htmx 2.0.11, Alpine.js 3.17.6 — локально, без CDN)
locale/            переводы
tests/             pytest
```

Настройки выбираются переменной `DJANGO_SETTINGS_MODULE`: `manage.py` по умолчанию берёт `dev`, `wsgi/asgi` — `prod`, pytest — `test`.
В проде обязательны `SECRET_KEY`, `ALLOWED_HOSTS` (на Render подставляется сам), `DATABASE_URL`.
