"""Slim the self-hosted woff2 files (run by hand after replacing a font; needs fonttools + brotli).

Each file keeps only the characters of its CSS unicode-range (the browser never asks it for
anything else) and the OpenType features the site uses. Variable weight axes are kept; the text
serif's axis is narrowed to the 400-700 the site sets it in (its @font-face says the same).
Only unused glyphs, weights, stylistic sets and hinting go.

    pip install fonttools brotli
    python scripts/subset_fonts.py static/fonts/*.woff2
"""

import sys
from pathlib import Path

from fontTools import subset
from fontTools.ttLib import TTFont
from fontTools.varLib import instancer

CYRILLIC = [0x0301, *range(0x0400, 0x0460), 0x0490, 0x0491, 0x04B0, 0x04B1, 0x2116]
LATIN = [
    *range(0x0000, 0x0100),
    0x0131, 0x0152, 0x0153, 0x02BB, 0x02BC, 0x02C6, 0x02DA, 0x02DC, 0x0304, 0x0308, 0x0329,
    *range(0x2000, 0x2070),
    0x20AC, 0x2122, 0x2191, 0x2193, 0x2212, 0x2215, 0xFEFF, 0xFFFD,
]  # fmt: skip
WEIGHTS = {"source-serif-4": (400, 700)}  # file prefix -> wght range kept
FEATURES = ["kern", "liga", "calt", "ccmp", "locl", "mark", "mkmk", "tnum", "lnum", "pnum", "zero", "case"]


def slim(path: Path) -> tuple[int, int]:
    before = path.stat().st_size
    font = TTFont(path)
    options = subset.Options()
    options.flavor = "woff2"
    options.layout_features = FEATURES
    options.hinting = False
    options.desubroutinize = True
    options.name_IDs = [0, 1, 2, 3, 4, 5, 6]  # keep the copyright, names and version (OFL)
    options.notdef_outline = True
    sub = subset.Subsetter(options)
    sub.populate(unicodes=CYRILLIC if "cyrillic" in path.name else LATIN)
    sub.subset(font)
    limit = next((w for prefix, w in WEIGHTS.items() if path.name.startswith(prefix)), None)
    if limit and "fvar" in font:
        font = instancer.instantiateVariableFont(font, {"wght": limit})
    font.flavor = "woff2"
    font.save(path)
    return before, path.stat().st_size


if __name__ == "__main__":
    total = [0, 0]
    for name in sys.argv[1:]:
        before, after = slim(Path(name))
        total[0] += before
        total[1] += after
        print(f"{Path(name).name:42s} {before // 1024:4d} KB -> {after // 1024:4d} KB")
    print(f"total {total[0] // 1024} KB -> {total[1] // 1024} KB")
