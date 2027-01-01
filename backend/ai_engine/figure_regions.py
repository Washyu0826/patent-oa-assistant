"""Q8: where the figures are on a drawing page, and which label belongs to which.

Nothing in the running product calls this yet; a later step can crop each region
and ask a local vision model about it.
"""

from __future__ import annotations

import contextlib
import re

import pypdfium2 as pdfium

from backend.ai_engine import pdf_parser
from backend.shared.config import settings

Rect = tuple[float, float, float, float]  # x0, y0, x1, y1 in points, y from the top

# Caption patterns mapping a figure label to its drawing region.
#   western: "FIG. 1", "FIG 2A", "FIGURE 3", "Figs. 4" …
#   CJK:     「第 1 圖」「第三圖」「第2图」 (TW 圖 + CN 简体 图)
_FIG_CAPTION_RE = re.compile(
    r"FIG(?:URE)?S?\.?\s*(?P<western>\d{1,3}[A-Za-z]?)"
    r"|第\s*(?P<cjk>[0-9０-９一二三四五六七八九十百]{1,4})\s*[圖图]",
    re.IGNORECASE,
)

_CJK_DIGIT_MAP = str.maketrans("０１２３４５６７８９", "0123456789")
_CJK_NUMERALS = {
    "一": 1, "二": 2, "三": 3, "四": 4, "五": 5,
    "六": 6, "七": 7, "八": 8, "九": 9, "十": 10,
}  # fmt: skip

# Clustering / filtering knobs (PDF points; 72 pt = 1 inch).
_CLUSTER_GAP_PT = 24.0  # rects closer than this merge into one figure region
_MIN_REGION_AREA_PT2 = 400.0  # drop clusters smaller than ~20×20pt (stray rules)
_CAPTION_MAX_DIST_PT = 200.0  # a caption further than this is not "for" a region


def _normalise_fig_label(match: re.Match[str]) -> str:
    """Normalise a caption regex match to a plain figure label string.

    "FIG. 2A" -> "2A"; 「第３圖」-> "3"; 「第三圖」-> "3". CJK numerals are
    resolved for the common 1–99 range (十/廿 composition); anything exotic is
    returned verbatim — the label is an identifier, not arithmetic.
    """
    western = match.group("western")
    if western:
        return western.upper()
    raw = (match.group("cjk") or "").translate(_CJK_DIGIT_MAP)
    if raw.isdigit():
        return str(int(raw))
    # CJK numeral composition: 三 -> 3, 十 -> 10, 十五 -> 15, 二十一 -> 21.
    total, current = 0, 0
    for ch in raw:
        val = _CJK_NUMERALS.get(ch)
        if val is None:
            return raw  # unexpected char — return verbatim
        if val == 10:
            total += (current or 1) * 10
            current = 0
        else:
            current = val
    return str(total + current) if (total or current) else raw


def _rects_close(a: Rect, b: Rect, gap: float) -> bool:
    """True when the two come within ``gap`` of each other."""
    return a[0] - gap < b[2] and b[0] - gap < a[2] and a[1] - gap < b[3] and b[1] - gap < a[3]


def _union(a: Rect, b: Rect) -> Rect:
    return min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3])


def _cluster_rects(items: list[tuple[Rect, str]], gap: float) -> list[tuple[Rect, set[str]]]:
    """Agglomerate (rect, source) items into merged regions.

    Classic union-by-merge loop: keep folding any two clusters whose bounding
    boxes come within ``gap`` of each other until a fixed point. O(n²) per
    pass, fine for the tens-to-hundreds of strokes a patent drawing page has.
    """
    clusters: list[tuple[Rect, set[str]]] = [(r, {src}) for r, src in items]
    merged = True
    while merged:
        merged = False
        out: list[tuple[Rect, set[str]]] = []
        for rect, sources in clusters:
            for i, (orect, osources) in enumerate(out):
                if _rects_close(rect, orect, gap):
                    out[i] = (_union(orect, rect), osources | sources)
                    merged = True
                    break
            else:
                out.append((rect, sources))
        clusters = out
    return clusters


def _drawn(page: pdfium.PdfPage) -> list[tuple[Rect, str]]:
    """Every raster image and vector stroke of the page, y counted from the top."""
    height = page.get_height()
    names = {pdfium.raw.FPDF_PAGEOBJ_IMAGE: "image", pdfium.raw.FPDF_PAGEOBJ_PATH: "drawing"}
    out = []
    for obj in page.get_objects(filter=tuple(names)):
        try:
            left, bottom, right, top = obj.get_bounds()
        except pdfium.PdfiumError:  # a broken object must not kill the page
            continue
        out.append(((left, height - top, right, height - bottom), names[obj.type]))
    return out


def _captions(page: pdfium.PdfPage) -> list[tuple[str, str, Rect]]:
    """(label, text, rect) of every "FIG. N" / 「第 N 圖」."""
    height, out = page.get_height(), []
    with contextlib.closing(page.get_textpage()) as textpage:
        for i in range(textpage.count_rects()):
            left, bottom, right, top = textpage.get_rect(i)
            m = _FIG_CAPTION_RE.search(textpage.get_text_bounded(left, bottom, right, top))
            if m:
                out.append((_normalise_fig_label(m), m.group(0).strip(), (left, height - top, right, height - bottom)))
    return out


def _open_pdf(pdf_bytes: bytes) -> pdfium.PdfDocument:
    """In this process: nothing in the product calls this module yet. What strangers send is
    opened by ``backend.reader``; move this there before giving it such a file."""
    if not pdf_bytes:
        raise ValueError("empty PDF bytes")
    try:
        return pdfium.PdfDocument(pdf_bytes)
    except pdfium.PdfiumError as exc:
        if exc.err_code == pdfium.raw.FPDF_ERR_PASSWORD:
            raise PermissionError("PDF is password-protected. Decrypt before uploading.") from exc
        raise ValueError(f"not a valid PDF: {exc}") from exc


async def extract_figure_regions(
    pdf_bytes: bytes,
    page_index: int,
    *,
    security_level: str = "public",
) -> list[dict]:
    """Q8 P1 — detect per-figure regions on a (drawing) page.

    Layout-based detector, fully on-prem (PDFium only — no LLM call):

      1. Collect raster-image placements (image objects) and vector-drawing strokes (path objects).
      2. Agglomerate them into figure-sized clusters (rects within
         ``_CLUSTER_GAP_PT`` of each other merge; sub-``_MIN_REGION_AREA_PT2``
         clusters — stray rules/underlines — are dropped).
      3. Match "FIG. N" / 「第 N 圖」 caption text blocks to the nearest
         cluster so each region carries its figure label.

    Returns a list of region dicts, top-to-bottom::

        {
          "page":    int,                  # 0-indexed page
          "figure":  str | None,           # normalised label ("1", "2A") or None
          "caption": str | None,           # matched caption text, e.g. "FIG. 1"
          "bbox":    [x0, y0, x1, y1],     # PDF points, page coordinate space
          "sources": ["image" | "drawing", ...],
        }

    A text-only page (no images, no vector art) yields ``[]`` — the historical
    stub contract callers already rely on. A future Vision pass can crop each
    ``bbox`` and ask "what does numeral 102 point at"; the routing guard below
    already enforces that a confidential doc's crops could only ever go to an
    on-prem backend (invariant #7 / Q15).

    Raises ``ValueError`` for empty/invalid PDF bytes or an out-of-range
    ``page_index``; ``PermissionError`` for an encrypted PDF — mirroring
    ``extract_pdf_text`` so callers handle one error surface.
    """
    if pdf_parser._is_confidential(security_level):
        # Defense-in-depth, same as `_resolve_ocr_backend`: refuse to even
        # *contemplate* cloud figure extraction for a privileged doc. Checked
        # BEFORE parsing so a misconfigured caller is refused outright.
        if settings.OCR_BACKEND not in pdf_parser.LOCAL_OCR_BACKENDS:
            raise RuntimeError(
                f"figure-region extraction for confidential document "
                f"(security_level={security_level!r}) requires an on-prem "
                f"backend; OCR_BACKEND={settings.OCR_BACKEND!r} is forbidden "
                "(invariant #7 / Q15). Cloud Vision figure crops are not "
                "allowed for confidential cases."
            )

    with contextlib.closing(_open_pdf(pdf_bytes)) as doc:
        if not 0 <= page_index < len(doc):
            raise ValueError(f"page_index {page_index} out of range for a {len(doc)}-page PDF")
        page = doc[page_index]
        clusters = [
            (rect, sources)
            for rect, sources in _cluster_rects(_drawn(page), _CLUSTER_GAP_PT)
            if (rect[2] - rect[0]) * (rect[3] - rect[1]) >= _MIN_REGION_AREA_PT2
        ]
        captions = _captions(page) if clusters else []

    regions: list[dict] = []
    for rect, sources in clusters:
        best: tuple[float, str, str] | None = None  # (dist, label, caption)
        cx, cy = (rect[0] + rect[2]) / 2, (rect[1] + rect[3]) / 2
        for label, text, cap in captions:
            px, py = (cap[0] + cap[2]) / 2, (cap[1] + cap[3]) / 2
            # Distance to the region EDGE matters more than to its center for big
            # figures whose caption hugs the bottom edge.
            edge_dy = max(cap[1] - rect[3], rect[1] - cap[3], 0.0)
            score = min(((cx - px) ** 2 + (cy - py) ** 2) ** 0.5, edge_dy + abs(cx - px))
            if score <= _CAPTION_MAX_DIST_PT and (best is None or score < best[0]):
                best = (score, label, text)
        regions.append(
            {
                "page": page_index,
                "figure": best[1] if best else None,
                "caption": best[2] if best else None,
                "bbox": [round(v, 2) for v in rect],
                "sources": sorted(sources),
            }
        )
    regions.sort(key=lambda r: (r["bbox"][1], r["bbox"][0]))
    return regions
