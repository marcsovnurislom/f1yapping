# Деплой F(1Y)apping бесплатно

Схема: **Render** (сайт) + **Neon** (база PostgreSQL) + **Cloudflare R2** (картинки) +
**GitHub Actions** (часы: синхронизация F1, отложенные статьи, Telegram). Всё на бесплатных тарифах.
Займёт около получаса, из них большая часть — регистрация в трёх сервисах.

Почему так:
- бесплатная база Render живёт ограниченное время, а Neon хранит данные бессрочно;
- диск бесплатного Render стирается при каждом деплое, поэтому обложки и картинки хранятся в R2;
- бесплатный сайт на Render засыпает, поэтому расписание работает в GitHub Actions, а не на сервере.

## Бесплатные лимиты (проверено 5 декабря 2026)

| Сервис | Что даёт бесплатно | Что важно знать |
|---|---|---|
| Render, web service Free | 750 часов в месяц на аккаунт, 512 МБ памяти | Засыпает через 15 минут без посетителей; первый заход после сна открывается около минуты |
| Neon, Free | 1 ГБ на проект, 100 CU-часов в месяц | Засыпает через 5 минут без запросов, просыпается за секунды. Сайту с демо-данными хватает с запасом |
| Cloudflare R2 | 10 ГБ, 1 млн записей и 10 млн чтений в месяц, исходящий трафик бесплатный | Cloudflare может попросить привязать карту; в пределах лимита ничего не списывается |
| GitHub Actions | Для публичного репозитория без ограничения минут | Запуски по расписанию могут опаздывать на 5–15 минут; GitHub выключает расписание, если в репозитории 60 дней не было коммитов |

Условия меняются: перед стартом загляните на страницы цен Render, Neon и Cloudflare R2.

## 1. База: Neon

1. Зарегистрируйтесь на https://neon.com и создайте проект (Postgres 16 или новее), регион
   **AWS Europe Central (Frankfurt)**: рядом с сервером Render, страницы будут быстрее.
2. На странице проекта нажмите **Connect**, выключите **Connection pooling** и скопируйте строку вида
   `postgresql://user:password@ep-....eu-central-1.aws.neon.tech/neondb?sslmode=require`.
   Это `DATABASE_URL`. Её никому не показывайте и в репозиторий не кладите.

## 2. Картинки: Cloudflare R2

1. В панели Cloudflare откройте **R2 Object Storage** и создайте бакет, например `f1yapping`.
2. В настройках бакета: **Settings → Public access → R2.dev subdomain → Allow**. Появится адрес
   `https://pub-….r2.dev`: это `MEDIA_PUBLIC_URL`. Адрес r2.dev подходит для старта; когда будет свой
   домен, подключите его там же (**Custom Domains**) и поменяйте `MEDIA_PUBLIC_URL`.
3. **R2 → Manage API tokens → Create API token**, права **Object Read & Write**, только этот бакет.
   Сохраните:
   - Access Key ID → `MEDIA_ACCESS_KEY_ID`
   - Secret Access Key → `MEDIA_SECRET_ACCESS_KEY`
   - endpoint `https://<account id>.r2.cloudflarestorage.com` → `MEDIA_ENDPOINT_URL`
4. Имя бакета → `MEDIA_BUCKET`.

## 3. Сайт: Render

1. Зарегистрируйтесь на https://render.com через GitHub.
2. **New → Blueprint**, выберите репозиторий `f1yapping`. Render прочитает `render.yaml` и спросит
   значения, которые не хранятся в репозитории:

   | Переменная | Значение |
   |---|---|
   | `DATABASE_URL` | строка из Neon (шаг 1) |
   | `DJANGO_SUPERUSER_USERNAME` | ваш логин админа, **не** `admin` (это имя занято демо) |
   | `DJANGO_SUPERUSER_PASSWORD` | длинный пароль |
   | `MEDIA_BUCKET`, `MEDIA_ENDPOINT_URL`, `MEDIA_ACCESS_KEY_ID`, `MEDIA_SECRET_ACCESS_KEY`, `MEDIA_PUBLIC_URL` | из R2 (шаг 2) |
   | `SITE_URL` | пусто, пока нет своего домена (возьмётся `https://<имя>.onrender.com`) |
   | `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` | пусто, если автопостинг не нужен |

   `SECRET_KEY` Render придумает сам.
3. **Apply**. Первая сборка идёт минут 5. При первом запуске сайт сам создаёт таблицы, ваш аккаунт
   админа, загружает сезон F1 из файлов репозитория и (при `DEMO_CONTENT=1`) 14 демо-статей.
   Это идёт в фоне ещё минуту-две: если главная пустая, обновите страницу чуть позже.
4. Откройте `https://<имя>.onrender.com/ru/` и войдите своим логином. Админка: `/ru/admin/`.
   Роли авторам выдаются там же: пользователь → группы → **Author**.

Демо-пользователи `admin`, `author`, `reader` на публичном сайте создаются **без пароля** и войти не
могут: пароли из README работают только локально. Когда появятся настоящие статьи, поставьте
`DEMO_CONTENT=0` и удалите демо-статьи в админке (Статьи → фильтр «is demo» → «Да»).

## 4. Часы: GitHub Actions

Workflow `.github/workflows/cron.yml` раз в 30 минут публикует отложенные статьи, отправляет новые
в Telegram и подтягивает свежие результаты F1. Пока секретов нет, он запускается и сразу выходит.

1. В репозитории: **Settings → Secrets and variables → Actions → New repository secret**:
   - `DATABASE_URL` — та же строка Neon;
   - `SITE_URL` — адрес сайта, например `https://f1yapping.onrender.com` (нужен для ссылок в Telegram);
   - `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` — только если нужен автопостинг.
2. **Actions → Cron → Run workflow**: первый запуск вручную. Зелёная галочка — всё работает.

Отложенная статья появляется у читателей точно в срок и без cron. Cron лишь меняет её статус и
отправляет пост в Telegram.

## 5. Telegram (по желанию)

1. Создайте бота у @BotFather, получите токен.
2. Добавьте бота администратором в канал (право публиковать сообщения).
3. `TELEGRAM_CHAT_ID` — `@имя_канала` или числовой id вида `-100…`.
4. Задайте токен и id в Render **и** в секретах GitHub (шаг 4). Демо-статьи в канал не уходят.

## Если что-то не так

- **Render пишет «Deploy failed»**: откройте **Logs**. `MEDIA_BACKEND=s3 needs …` — не заполнена
  переменная R2. `SECRET_KEY must be set` — удалите и заново создайте Blueprint.
- **Ошибка 400 Bad Request** на своём домене: добавьте домен в `ALLOWED_HOSTS` (через запятую) и
  `SITE_URL`.
- **Картинки не открываются**: проверьте, что в R2 включён публичный доступ и `MEDIA_PUBLIC_URL`
  совпадает с адресом бакета.
- **Cron красный**: откройте запуск в **Actions**. Чаще всего неверный `DATABASE_URL`.

## Потом: свой сервер и домен

Код не зависит от хостинга, всё настраивается переменными окружения. На VPS с Docker:

```bash
git clone https://github.com/marcsovnurislom/f1yapping.git && cd f1yapping
cp .env.example .env   # заполните DOMAIN, POSTGRES_PASSWORD, SECRET_KEY (и R2, если картинки остаются там)
docker compose -f docker-compose.prod.yml up -d --build
```

Поднимутся база, сайт, воркер (расписание каждую минуту, вместо GitHub Actions) и Caddy, который сам
получит HTTPS-сертификат для `DOMAIN`. DNS-запись домена должна указывать на сервер.

Переезд данных из Neon:

```bash
pg_dump "<DATABASE_URL из Neon>" --no-owner --format=custom > f1yapping.dump
docker compose -f docker-compose.prod.yml exec -T db pg_restore -U f1yapping -d f1yapping --clean --no-owner < f1yapping.dump
```

Картинки можно оставить в R2 (`MEDIA_BACKEND=s3`) или скопировать на сервер (например, `rclone`) и
поставить `MEDIA_BACKEND=local`.
