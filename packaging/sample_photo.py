"""The sample letter as somebody would photograph it on a desk.

    python packaging/sample_photo.py <out.jpg>

Same text as the sample in the product (frontend/src/lib/letterSample.js): a
synthetic notice for a fictional applicant. Printed in 標楷體 on A4, then given
what a phone adds: a slight turn, perspective, uneven light, a little blur.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parents[1]
KAI = "C:/Windows/Fonts/kaiu.ttf"
PAGE = (1654, 2339)  # A4 at 200 dpi
MARGIN, SIZE, LEADING = 170, 33, 50


def sample_text() -> str:
    source = (ROOT / "frontend/src/lib/letterSample.js").read_text(encoding="utf-8")
    return re.search(r"SAMPLE_NOTICE = `(.*?)`", source, re.S).group(1)


def print_page(text: str) -> Image.Image:
    page = Image.new("RGB", PAGE, (252, 251, 248))
    draw = ImageDraw.Draw(page)
    font = ImageFont.truetype(KAI, SIZE)
    title = ImageFont.truetype(KAI, 46)
    y, printed = 84, 0
    for raw in text.split("\n"):
        if not raw.strip():
            y += 20
            continue
        printed += 1
        if printed <= 3:  # that it is made up, then the letterhead
            first = printed == 1
            draw.text((PAGE[0] / 2, y), raw.strip(), font=font if first else title, fill=(28, 28, 30), anchor="ma")
            y += 44 if first else 66
            continue
        line, x = "", MARGIN + (len(raw) - len(raw.lstrip())) * 11
        for ch in raw.strip():
            if draw.textlength(line + ch, font=font) > PAGE[0] - MARGIN - x and ch not in "，。；、）」":
                draw.text((x, y), line, font=font, fill=(34, 34, 36))
                y, line = y + LEADING, ch
            else:
                line += ch
        draw.text((x, y), line, font=font, fill=(34, 34, 36))
        y += LEADING
    if y > PAGE[1] - 60:
        sys.exit(f"sample_photo: the letter does not fit on one page ({y} px)")
    return page


def solve(a: list[list[float]], b: list[float]) -> list[float]:
    """Gaussian elimination, enough for the eight numbers of a perspective."""
    n = len(b)
    m = [row[:] + [v] for row, v in zip(a, b, strict=True)]
    for i in range(n):
        p = max(range(i, n), key=lambda r: abs(m[r][i]))
        m[i], m[p] = m[p], m[i]
        for r in range(n):
            if r != i:
                k = m[r][i] / m[i][i]
                m[r] = [x - k * y for x, y in zip(m[r], m[i], strict=True)]
    return [m[i][n] / m[i][i] for i in range(n)]


def photograph(page: Image.Image) -> Image.Image:
    w, h = 2100, 2800
    corners = [(262, 196), (1868, 262), (1934, 2604), (176, 2560)]  # where the paper's corners land
    rows, values = [], []
    for (x, y), (u, v) in zip(corners, [(0, 0), (PAGE[0], 0), PAGE, (0, PAGE[1])], strict=True):
        rows += [[x, y, 1, 0, 0, 0, -u * x, -u * y], [0, 0, 0, x, y, 1, -v * x, -v * y]]
        values += [u, v]
    lens = solve(rows, values)
    paper = page.transform((w, h), Image.PERSPECTIVE, lens, Image.BICUBIC)
    mask = Image.new("L", PAGE, 255).transform((w, h), Image.PERSPECTIVE, lens, Image.BICUBIC)

    desk = Image.linear_gradient("L").rotate(90).resize((w, h))
    desk = Image.merge("RGB", [desk.point(lambda v, k=k: int(k * (0.78 + v / 255 * 0.3))) for k in (142, 112, 84)])
    shadow = Image.new("L", (w, h), 0)
    shadow.paste(120, (26, 34), mask)
    desk = Image.composite(Image.new("RGB", (w, h), (40, 30, 22)), desk, shadow.filter(ImageFilter.GaussianBlur(26)))
    photo = Image.composite(paper, desk, mask)

    light = Image.radial_gradient("L").resize((w * 2, h * 2)).crop((w // 3, h // 4, w // 3 + w, h // 4 + h))
    dim = Image.composite(Image.new("RGB", (w, h), (58, 50, 40)), photo, light.point(lambda v: int(v * 0.34)))
    return dim.filter(ImageFilter.GaussianBlur(0.9))


def main() -> int:
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    photograph(print_page(sample_text())).save(sys.argv[1], quality=84)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
