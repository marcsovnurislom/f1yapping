# F(1Y)apping web image: Render (render.yaml) or any server with Docker (docker-compose.prod.yml).
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app
RUN useradd --create-home --uid 1000 app

COPY requirements.txt requirements-prod.txt ./
RUN pip install -r requirements-prod.txt

COPY . .
# Static files are collected into the image (WhiteNoise serves them). The key is only for this step.
RUN DJANGO_SETTINGS_MODULE=config.settings.prod SECRET_KEY=build-only-not-secret \
    python manage.py collectstatic --noinput \
 && mkdir -p media && chown app:app media

USER app
ENV DJANGO_SETTINGS_MODULE=config.settings.prod \
    PORT=8000
EXPOSE 8000
CMD ["sh", "scripts/start-web.sh"]
