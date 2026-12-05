"""The share picture of a Лаборатория link (1200×630 PNG): the tabloid headline on yellow.

The site's fonts come as woff2 files split into Cyrillic and Latin halves, so every character
is drawn with the half that has it.
"""

from __future__ import annotations

from io import BytesIO
from pathlib import Path

from django.conf import settings
from PIL import Image, ImageDraw, ImageFont

W, H = 1200, 630
PAD = 64
YELLOW, INK, RED, BLUE, WHITE = "#fff200", "#000000", "#e2001a", "#1d2cf3", "#ffffff"
FONTS = Path(settings.BASE_DIR) / "static" / "fonts"


def _faces(size: int) -> tuple[ImageFont.FreeTypeFont, ImageFont.FreeTypeFont]:
    return (
        ImageFont.truetype(str(FONTS / "fsec-cyrillic-900.woff2"), size),
        ImageFont.truetype(str(FONTS / "fsec-latin-900.woff2"), size),
    )


def _cyrillic(ch: str) -> bool:
    return "Ѐ" <= ch <= "ӿ" or ch == "№"


def _runs(text: str, faces) -> list[tuple[str, ImageFont.FreeTypeFont]]:
    runs: list[tuple[str, ImageFont.FreeTypeFont]] = []
    for ch in text:
        face = faces[0] if _cyrillic(ch) else faces[1]
        if runs and runs[-1][1] is face:
            runs[-1] = (runs[-1][0] + ch, face)
        else:
            runs.append((ch, face))
    return runs


def _width(text: str, faces) -> float:
    return sum(face.getlength(part) for part, face in _runs(text, faces))


def _draw(draw: ImageDraw.ImageDraw, xy: tuple[float, float], text: str, faces, fill: str) -> float:
    x, y = xy
    for part, face in _runs(text, faces):
        draw.text((x, y), part, font=face, fill=fill)
        x += face.getlength(part)
    return x


def _wrap(text: str, faces, width: int) -> list[str]:
    lines: list[str] = []
    for word in text.split():
        if lines and _width(f"{lines[-1]} {word}", faces) <= width:
            lines[-1] = f"{lines[-1]} {word}"
        else:
            lines.append(word)
    return lines


def _fit(text: str, width: int, height: int) -> tuple[list[str], tuple, int]:
    """The biggest size at which the headline fits the box."""
    for size in range(118, 40, -4):
        faces = _faces(size)
        lines = _wrap(text, faces, width)
        lonely = len(lines) > 1 and " " not in lines[-1]  # no last line of a single word
        fits = len(lines) * size * 0.98 <= height and all(_width(line, faces) <= width for line in lines)
        if fits and not lonely:
            return lines, faces, size
    faces = _faces(40)
    return _wrap(text, faces, width), faces, 40


def render(headline: str, without: str, label: str, site: str = "F(1Y)apping") -> bytes:
    image = Image.new("RGB", (W, H), YELLOW)
    draw = ImageDraw.Draw(image)

    # the livery stripe on top, as on the site's black boards
    draw.rectangle((0, 0, int(W * 0.62), 14), fill=BLUE)
    draw.rectangle((int(W * 0.62), 0, int(W * 0.88), 14), fill=INK)
    draw.rectangle((int(W * 0.88), 0, W, 14), fill=RED)

    small = _faces(30)
    lab = label.upper()
    draw.rectangle((PAD, 48, PAD + _width(lab, small) + 28, 92), fill=INK)
    _draw(draw, (PAD + 12, 52), lab, small, YELLOW)

    lines, faces, size = _fit(headline.upper(), W - 2 * PAD, 340)
    y = 124
    for line in lines:
        _draw(draw, (PAD, y), line, faces, INK)
        y += int(size * 0.98)

    # bottom bar: the site name, (1Y) in yellow, and who is missing
    draw.rectangle((0, H - 96, W, H), fill=INK)
    logo = _faces(46)
    head, one_y, tail = site.partition("(1Y)")
    x = _draw(draw, (PAD, H - 78), head, logo, WHITE)
    draw.rectangle((x + 2, H - 82, x + _width(one_y, logo) + 10, H - 18), fill=YELLOW)
    x = _draw(draw, (x + 6, H - 78), one_y, logo, INK)
    _draw(draw, (x + 8, H - 78), tail, logo, WHITE)
    if without:
        note = _faces(28)
        text = without.upper()
        while _width(text, note) > W - 2 * PAD - 420 and len(text) > 4:
            text = text[:-2].rstrip(" ,") + "…"
        _draw(draw, (W - PAD - _width(text, note), H - 66), text, note, YELLOW)

    out = BytesIO()
    image.save(out, "PNG", optimize=True)
    return out.getvalue()
