"""News business logic: uploads, the article body, the publishing lifecycle, comments, reactions.

Views only call these functions; nothing here reads the request.
"""

from __future__ import annotations

import html
import io
import re
from dataclasses import dataclass
from datetime import datetime, timedelta

import nh3
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.db import transaction
from django.utils import timezone
from django.utils.safestring import SafeString, mark_safe
from django.utils.text import slugify
from django.utils.translation import gettext as _
from PIL import Image, ImageOps, UnidentifiedImageError

from .models import Article, ArticleImage, Comment, Reaction

# ---------- images ----------

ALLOWED_FORMATS = {"JPEG", "PNG", "WEBP"}
MAX_PIXELS = 40_000_000  # a 10 MB file can still unpack into a huge bitmap
COVER_RATIO = 16 / 9
RATIO_TOLERANCE = 0.01
MIN_COVER_WIDTH = 800
BODY_MAX_WIDTH = 1600
WEBP_QUALITY = 82


def read_image(upload) -> Image.Image:
    """Open an upload as a picture, judging by its content, not its name. Returns RGB, upright."""
    if upload.size > settings.NEWS_UPLOAD_MAX_BYTES:
        raise ValidationError(_("Файл больше 10 МБ."))
    try:
        upload.seek(0)
        probe = Image.open(upload)
        fmt = probe.format
        if fmt not in ALLOWED_FORMATS:
            raise ValidationError(_("Подходят только JPG, PNG и WebP."))
        if probe.width * probe.height > MAX_PIXELS:
            raise ValidationError(_("Картинка слишком большая по пикселям."))
        probe.verify()
        upload.seek(0)
        image = Image.open(upload)
        image.load()
    except (UnidentifiedImageError, OSError, SyntaxError) as exc:
        raise ValidationError(_("Это не картинка или файл повреждён.")) from exc
    image = ImageOps.exif_transpose(image)
    if image.mode in ("RGBA", "LA", "P"):
        image = image.convert("RGBA")
        flat = Image.new("RGB", image.size, "white")
        flat.paste(image, mask=image.getchannel("A"))
        return flat
    return image.convert("RGB")


def _center_16_9(width: int, height: int) -> tuple[int, int, int, int]:
    if width / height > COVER_RATIO:
        w = round(height * COVER_RATIO)
        return (width - w) // 2, 0, w, height
    h = round(width / COVER_RATIO)
    return 0, (height - h) // 2, width, h


def crop_cover(image: Image.Image, box: tuple[float, float, float, float] | None = None) -> Image.Image:
    """Cut the cover to 16:9. The box comes from Cropper.js (x, y, w, h in image pixels); if it is
    missing, off the picture or not 16:9, the server cuts by itself, from the centre."""
    x, y, w, h = 0, 0, image.width, image.height
    if box:
        bx, by, bw, bh = (round(v) for v in box)
        bx, by = max(bx, 0), max(by, 0)
        bw, bh = min(bw, image.width - bx), min(bh, image.height - by)
        if bw > 0 and bh > 0:
            x, y, w, h = bx, by, bw, bh
    if abs(w / h - COVER_RATIO) / COVER_RATIO > RATIO_TOLERANCE:
        cx, cy, w, h = _center_16_9(w, h)
        x, y = x + cx, y + cy
    if w < MIN_COVER_WIDTH:
        raise ValidationError(
            _("Обложка слишком маленькая: нужно хотя бы %(n)s пикселей в ширину.") % {"n": MIN_COVER_WIDTH}
        )
    return image.crop((x, y, x + w, y + h))


def _webp(image: Image.Image, width: int) -> tuple[ContentFile, tuple[int, int]]:
    if image.width > width:
        image = image.resize((width, round(image.height * width / image.width)), Image.Resampling.LANCZOS)
    out = io.BytesIO()
    image.save(out, "WEBP", quality=WEBP_QUALITY, method=4)
    return ContentFile(out.getvalue()), image.size


def save_cover(article: Article, image: Image.Image) -> None:
    """Store the cropped cover in three widths (no upscaling); file names end with the real width."""
    stem = f"{article.pk}-{timezone.now():%Y%m%d%H%M%S}"
    old = [f.name for f in (article.cover_lg, article.cover_md, article.cover_sm) if f]
    for field, width in zip(("cover_lg", "cover_md", "cover_sm"), settings.NEWS_COVER_WIDTHS, strict=True):
        real = min(width, image.width)
        content, size = _webp(image, real)
        getattr(article, field).save(f"{stem}-{real}.webp", content, save=False)
        if field == "cover_lg":
            article.cover_w, article.cover_h = size
    article.save()
    storage = article.cover_lg.storage
    for name in old:
        storage.delete(name)


def save_body_image(upload, user) -> ArticleImage:
    image = read_image(upload)
    content, (picture_w, picture_h) = _webp(image, min(BODY_MAX_WIDTH, image.width))
    picture = ArticleImage(uploaded_by=user, width=picture_w, height=picture_h)
    picture.file.save(f"{timezone.now():%Y%m%d%H%M%S%f}.webp", content, save=True)
    return picture


# ---------- the body: Editor.js blocks → safe HTML ----------

INLINE_TAGS = {"b", "strong", "i", "em", "a", "br", "mark", "code", "u", "s"}
BLOCK_TYPES = {"paragraph", "header", "list", "quote", "image"}


def clean_inline(text) -> str:
    return nh3.clean(
        str(text or ""),
        tags=INLINE_TAGS,
        attributes={"a": {"href"}},
        url_schemes={"http", "https", "mailto"},
        link_rel="noopener nofollow ugc",
    )


def plain(text) -> str:
    return html.unescape(nh3.clean(str(text or ""), tags=set())).strip()


def _media_image(url: str) -> ArticleImage | None:
    prefix = settings.MEDIA_URL if settings.MEDIA_URL.startswith("/") else "/" + settings.MEDIA_URL
    if not isinstance(url, str) or not url.startswith(prefix + "news/body/"):
        return None
    return ArticleImage.objects.filter(file=url.removeprefix(prefix)).first()


def _clean_list_items(items, depth=0) -> list[dict]:
    cleaned = []
    for item in items if isinstance(items, list) else []:
        if isinstance(item, str):  # list tool v1
            item = {"content": item, "items": []}
        if not isinstance(item, dict):
            continue
        children = _clean_list_items(item.get("items"), depth + 1) if depth < 3 else []
        content = clean_inline(item.get("content"))
        if plain(content) or children:
            cleaned.append({"content": content, "items": children})
    return cleaned


def clean_body(data) -> tuple[dict, list[str]]:
    """Keep only known blocks with cleaned fields. Returns (body, errors).

    Every picture needs a caption (it is also the alt text) and must be one uploaded here.
    """
    errors: list[str] = []
    blocks = []
    raw = data.get("blocks") if isinstance(data, dict) else None
    for block in raw if isinstance(raw, list) else []:
        if not isinstance(block, dict) or block.get("type") not in BLOCK_TYPES:
            continue
        kind, d = block["type"], block.get("data") or {}
        if not isinstance(d, dict):
            continue
        if kind == "paragraph":
            text = clean_inline(d.get("text"))
            if plain(text):
                blocks.append({"type": kind, "data": {"text": text}})
        elif kind == "header":
            text = clean_inline(d.get("text"))
            level = d.get("level") if d.get("level") in (2, 3, 4) else 2
            if plain(text):
                blocks.append({"type": kind, "data": {"text": text, "level": level}})
        elif kind == "list":
            style = "ordered" if d.get("style") == "ordered" else "unordered"
            items = _clean_list_items(d.get("items"))
            if items:
                blocks.append({"type": kind, "data": {"style": style, "items": items}})
        elif kind == "quote":
            text = clean_inline(d.get("text"))
            if plain(text):
                blocks.append(
                    {"type": kind, "data": {"text": text, "caption": clean_inline(d.get("caption"))}}
                )
        elif kind == "image":
            url = (d.get("file") or {}).get("url") if isinstance(d.get("file"), dict) else None
            picture = _media_image(url)
            caption = clean_inline(d.get("caption"))
            if picture is None:
                errors.append(_("Картинка в тексте не найдена: загрузите её заново."))
                continue
            if not plain(caption):
                errors.append(_("У каждой картинки в тексте должна быть подпись."))
            blocks.append(
                {
                    "type": kind,
                    "data": {
                        "file": {"url": picture.file.url, "width": picture.width, "height": picture.height},
                        "caption": caption,
                        "stretched": bool(d.get("stretched")),
                    },
                }
            )
    return {"blocks": blocks}, list(dict.fromkeys(errors))


def _render_items(items, tag: str) -> str:
    inner = "".join(
        f"<li>{item['content']}{_render_items(item['items'], tag) if item.get('items') else ''}</li>"
        for item in items
    )
    return f"<{tag}>{inner}</{tag}>"


BODY_TAGS = INLINE_TAGS | {
    "p",
    "h2",
    "h3",
    "h4",
    "ul",
    "ol",
    "li",
    "blockquote",
    "cite",
    "figure",
    "figcaption",
    "img",
}
BODY_ATTRIBUTES = {
    "a": {"href"},
    "img": {"src", "alt", "width", "height", "loading", "decoding"},
    "figure": {"class"},
}


def render_body(body: dict) -> SafeString:
    """Server-side HTML for the stored blocks, passed through nh3 once more before it is trusted."""
    out = []
    for block in (body or {}).get("blocks", []):
        d = block.get("data", {})
        match block.get("type"):
            case "paragraph":
                out.append(f"<p>{d['text']}</p>")
            case "header":
                out.append(f"<h{d['level']}>{d['text']}</h{d['level']}>")
            case "list":
                out.append(_render_items(d["items"], "ol" if d["style"] == "ordered" else "ul"))
            case "quote":
                cite = f"<cite>{d['caption']}</cite>" if plain(d.get("caption")) else ""
                out.append(f"<blockquote><p>{d['text']}</p>{cite}</blockquote>")
            case "image":
                f = d["file"]
                size = f' width="{int(f["width"])}" height="{int(f["height"])}"' if f.get("width") else ""
                wide = " wide" if d.get("stretched") else ""
                src, alt = html.escape(f["url"]), html.escape(plain(d["caption"]))
                out.append(
                    f'<figure class="pic{wide}"><img src="{src}" alt="{alt}"{size} loading="lazy" '
                    f'decoding="async"><figcaption>{d["caption"]}</figcaption></figure>'
                )
    cleaned = nh3.clean(
        "".join(out),
        tags=BODY_TAGS,
        attributes=BODY_ATTRIBUTES,
        url_schemes={"http", "https", "mailto"},
        link_rel="noopener nofollow ugc",
    )
    return mark_safe(cleaned)


def body_text(body: dict) -> str:
    """Plain text of the body (search, descriptions)."""
    parts = []
    for block in (body or {}).get("blocks", []):
        d = block.get("data", {})
        if block.get("type") == "list":
            parts.extend(plain(i["content"]) for i in d.get("items", []))
        else:
            parts.append(plain(d.get("text") or d.get("caption")))
    return " ".join(p for p in parts if p)


# ---------- slugs ----------

TRANSLIT = str.maketrans(
    {
        "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "e", "ж": "zh", "з": "z",
        "и": "i", "й": "y", "к": "k", "л": "l", "м": "m", "н": "n", "о": "o", "п": "p", "р": "r",
        "с": "s", "т": "t", "у": "u", "ф": "f", "х": "h", "ц": "ts", "ч": "ch", "ш": "sh", "щ": "sch",
        "ъ": "", "ы": "y", "ь": "", "э": "e", "ю": "yu", "я": "ya",
    }
)  # fmt: skip


def unique_slug(title: str, exclude_pk: int | None = None) -> str:
    base = slugify(title.lower().translate(TRANSLIT))[:80].strip("-") or "article"
    slug, n = base, 2
    taken = Article.objects.exclude(pk=exclude_pk)
    while taken.filter(slug=slug).exists():
        slug, n = f"{base}-{n}", n + 1
    return slug


# ---------- lifecycle ----------


def publish(article: Article, now: datetime | None = None) -> Article:
    now = now or timezone.now()
    article.status = Article.Status.PUBLISHED
    if article.published_at is None or article.published_at > now:
        article.published_at = now
    article.save(update_fields=["status", "published_at", "updated_at"])
    from . import telegram

    telegram.queue(article)
    return article


def schedule(article: Article, when: datetime, now: datetime | None = None) -> Article:
    now = now or timezone.now()
    if when <= now:
        raise ValidationError(_("Время публикации должно быть в будущем."))
    article.status = Article.Status.SCHEDULED
    article.published_at = when
    article.save(update_fields=["status", "published_at", "updated_at"])
    return article


def to_draft(article: Article) -> Article:
    """Back to the drafts (an author un-schedules or edits a scheduled article into a draft)."""
    if article.status == Article.Status.SCHEDULED:
        article.published_at = None
    article.status = Article.Status.DRAFT
    article.save(update_fields=["status", "published_at", "updated_at"])
    return article


def archive(article: Article) -> Article:
    """ "Delete" for authors: the article leaves the site but stays in the database."""
    article.status = Article.Status.ARCHIVED
    article.save(update_fields=["status", "updated_at"])
    return article


def publish_due(now: datetime | None = None) -> int:
    """The scheduler's job: scheduled articles whose time has come become published."""
    now = now or timezone.now()
    due = list(Article.objects.filter(status=Article.Status.SCHEDULED, published_at__lte=now))
    Article.objects.filter(pk__in=[a.pk for a in due]).update(status=Article.Status.PUBLISHED, updated_at=now)
    from . import telegram

    for article in due:
        article.status = Article.Status.PUBLISHED
        telegram.queue(article)
    return len(due)


def ready_problems(article: Article) -> list[str]:
    """What is missing before an article may go out (publish or schedule)."""
    problems = []
    if not article.lead.strip():
        problems.append(_("Нужен лид: одна-две фразы под заголовком."))
    if not article.has_cover:
        problems.append(_("Нужна обложка."))
    elif not article.cover_alt.strip():
        problems.append(_("Опишите, что на обложке (это текст для незрячих читателей)."))
    if not (article.body or {}).get("blocks"):
        problems.append(_("Текст статьи пустой."))
    return problems


# ---------- comments and reactions ----------


@dataclass
class Limit:
    message: str


def comment_limit(user, now: datetime | None = None) -> Limit | None:
    """Simple anti-spam: a pause between comments and an hourly cap."""
    now = now or timezone.now()
    mine = Comment.objects.filter(author=user)
    pause = settings.NEWS_COMMENT_PAUSE_SECONDS
    if mine.filter(created_at__gt=now - timedelta(seconds=pause)).exists():
        return Limit(_("Слишком быстро: подождите %(n)s секунд между комментариями.") % {"n": pause})
    if mine.filter(created_at__gt=now - timedelta(hours=1)).count() >= settings.NEWS_COMMENTS_PER_HOUR:
        return Limit(_("Лимит комментариев на этот час исчерпан. Даже у радио бывает пауза."))
    return None


WHITESPACE = re.compile(r"\n{3,}")


def clean_comment(text: str) -> str:
    return WHITESPACE.sub("\n\n", (text or "").replace("\r\n", "\n")).strip()


@transaction.atomic
def set_reaction(article: Article, user, kind: str) -> str | None:
    """One reaction per reader. The same one again takes it back. Returns the reader's reaction now."""
    if kind not in Reaction.Kind.values:
        raise ValidationError("unknown reaction")
    current = Reaction.objects.select_for_update().filter(article=article, user=user).first()
    if current and current.kind == kind:
        current.delete()
        return None
    if current:
        current.kind = kind
        current.save(update_fields=["kind", "created_at"])
    else:
        Reaction.objects.create(article=article, user=user, kind=kind)
    return kind
