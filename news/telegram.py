"""Telegram autoposting: a published article goes to the channel as a short post with a link.

Off unless TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID are set. Demo articles are never posted.
Telegram builds the link preview (picture, title) from the article's Open Graph tags.
"""

from __future__ import annotations

import html
import json
import logging
import urllib.error
import urllib.request

from django.conf import settings
from django.utils import timezone

from .models import Article, TelegramPost

log = logging.getLogger(__name__)
API = "https://api.telegram.org/bot{token}/sendMessage"
MAX_ATTEMPTS = 5
TIMEOUT = 10


def enabled() -> bool:
    return bool(settings.TELEGRAM_BOT_TOKEN and settings.TELEGRAM_CHAT_ID)


def queue(article: Article) -> TelegramPost | None:
    """Put a freshly published article in the queue (once per article)."""
    if not enabled() or article.is_demo or not article.is_public:
        return None
    post, _created = TelegramPost.objects.get_or_create(article=article)
    return post


def message(article: Article, url: str) -> str:
    """The post: bold title, the lead, the link. HTML parse mode, so everything is escaped."""
    stamp = "САТИРА" if article.stamp == Article.Stamp.SATIRE else "ПОЧТИ ПРАВДА"
    if article.lang == Article.Lang.EN:
        stamp = "SATIRE" if article.stamp == Article.Stamp.SATIRE else "ALMOST TRUE"
    parts = [f"<b>{html.escape(article.title)}</b>"]
    if article.lead:
        parts.append(html.escape(article.lead))
    parts.append(f"{stamp} · {html.escape(url)}")
    return "\n\n".join(parts)


def article_url(article: Article) -> str:
    from django.utils import translation

    base = settings.SITE_URL.rstrip("/")
    with translation.override(article.lang):
        return f"{base}{article.get_absolute_url()}"


def send(text: str) -> int:
    """One sendMessage call. Returns the message id; raises on any failure."""
    body = json.dumps({"chat_id": settings.TELEGRAM_CHAT_ID, "text": text, "parse_mode": "HTML"}).encode()
    request = urllib.request.Request(
        API.format(token=settings.TELEGRAM_BOT_TOKEN),
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
            data = json.load(response)
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode(errors="replace")[:300]
        raise RuntimeError(f"HTTP {exc.code}: {detail}") from exc
    if not data.get("ok"):
        raise RuntimeError(str(data.get("description", data))[:300])
    return int(data["result"]["message_id"])


def send_pending(now=None) -> tuple[int, int]:
    """Send what is queued. Returns (sent, failed). Safe to run every minute."""
    if not enabled():
        return 0, 0
    if not settings.SITE_URL:
        log.warning("Telegram: SITE_URL is empty, posts would have no working link; nothing sent")
        return 0, 0
    now = now or timezone.now()
    sent = failed = 0
    pending = TelegramPost.objects.filter(status=TelegramPost.Status.PENDING).select_related("article")
    for post in pending:
        article = post.article
        if not article.is_public:  # archived or back to drafts while waiting
            post.status, post.error = TelegramPost.Status.FAILED, "article is not public any more"
            post.save(update_fields=["status", "error"])
            continue
        post.attempts += 1
        try:
            post.message_id = send(message(article, article_url(article)))
        except Exception as exc:  # network, Telegram refusal: keep for a retry
            post.error = str(exc)[:1000]
            if post.attempts >= MAX_ATTEMPTS:
                post.status = TelegramPost.Status.FAILED
            failed += 1
            log.warning(
                "Telegram post for %s failed (%s/%s): %s", article.pk, post.attempts, MAX_ATTEMPTS, exc
            )
        else:
            post.status, post.sent_at, post.error = TelegramPost.Status.SENT, now, ""
            sent += 1
        post.save()
    return sent, failed
