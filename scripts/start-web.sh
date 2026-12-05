#!/bin/sh
# Container start. Safe to run on every start: every step skips what is already done.
set -e

python manage.py migrate --noinput

# your admin account, once: set DJANGO_SUPERUSER_USERNAME and DJANGO_SUPERUSER_PASSWORD
if [ -n "$DJANGO_SUPERUSER_USERNAME" ] && [ -n "$DJANGO_SUPERUSER_PASSWORD" ]; then
  python manage.py createsuperuser --noinput --email "" >/dev/null 2>&1 \
    && echo "admin account $DJANGO_SUPERUSER_USERNAME created" \
    || echo "admin account $DJANGO_SUPERUSER_USERNAME already exists"
fi

# The first start loads this season's F1 data from fixtures/jolpica (no API calls) and, with
# DEMO_CONTENT=1, the demo articles. That takes a while on a small instance, so it runs in the
# background: the host sees the open port at once, the pages fill in a minute or two.
(
  python manage.py quickstart
  if [ "${DEMO_CONTENT:-0}" = "1" ]; then
    python manage.py seed_demo --force
  fi
) &

exec gunicorn config.wsgi \
  --bind "0.0.0.0:${PORT:-8000}" \
  --workers "${WEB_CONCURRENCY:-2}" \
  --timeout 60 \
  --access-logfile -
