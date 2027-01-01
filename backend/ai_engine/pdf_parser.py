"""PDF + DOCX text extraction with Vision OCR fallback (Day 2).

Layering rules (CLAUDE.md §4):
    - AI Engine module — runs inside the AI Engine FastAPI process.
    - Holds no business state. Does not write to any DB.
    - All cloud LLM access goes through `llm_client.vision_ocr` so cost
      accounting + retry + confidential-routing all stay centralised.

Public surface:
    extract_pdf_text(pdf_bytes, max_pages=100, security_level="public")
        -> ExtractResult

    extract_docx_text(docx_bytes) -> ExtractResult

File bytes never touch disk, and are opened in another process
(``backend.reader``): what arrives here is text and pixels.
"""

from __future__ import annotations

import asyncio
import logging
import re
from typing import Any, TypedDict

from backend import reader
from backend.ai_engine import llm_client, ocr_letter, ocr_local
from backend.shared.config import settings

logger = logging.getLogger(__name__)


# ---------- OCR backend dispatch (Q8 / invariant #7) ------------------------


def _is_confidential(security_level: str) -> bool:
    return security_level in settings.LOCAL_LLM_FOR_SECURITY_LEVELS


# On-prem OCR engines — the only ones a confidential page may reach.
LOCAL_OCR_BACKENDS = frozenset({"paddleocr-vl", "tesseract"})


def _resolve_ocr_backend(security_level: str) -> str:
    """Decide which OCR backend a page should use, enforcing the Q15/invariant
    #7 rule that confidential docs MUST stay on-prem.

    Returns one of: "paddleocr-vl" | "tesseract" | "vision" | "mock".

    Raises RuntimeError (defense-in-depth) if a confidential/top_secret doc is
    configured for anything other than an on-prem backend (paddleocr-vl or
    tesseract) — rather than silently leaking privileged pages to cloud OCR.
    The gateway already blocks confidential uploads at the edge; this is the
    OCR-layer backstop.
    """
    backend = settings.OCR_BACKEND
    if _is_confidential(security_level):
        if backend not in LOCAL_OCR_BACKENDS:
            raise RuntimeError(
                f"confidential document (security_level={security_level!r}) "
                f"requires an on-prem OCR_BACKEND (paddleocr-vl or tesseract); got "
                f"OCR_BACKEND={backend!r}. Cloud/mock OCR is forbidden for "
                "confidential cases (invariant #7 / Q15)."
            )
    return backend


async def _ocr_page(png_bytes: bytes, *, security_level: str) -> tuple[str, dict]:
    """Route one rendered page through the configured OCR backend.

    - paddleocr-vl → on-prem PaddleOCR-VL (Q14 primary); falls back to
      Tesseract (also on-prem) when paddleocr isn't installed — never to cloud.
    - tesseract    → on-prem Tesseract (threadpool; cost-free).
    - vision       → cloud Claude Vision via llm_client.vision_ocr.
    - mock         → deterministic MockLLM placeholder (default; tests/demo).

    Confidential docs are restricted to the on-prem backends by
    `_resolve_ocr_backend`.
    """
    backend = _resolve_ocr_backend(security_level)
    if backend == "paddleocr-vl":
        try:
            return await ocr_local.ocr_image_paddle(image_bytes=png_bytes, mime="image/png")
        except RuntimeError as exc:
            logger.warning("PaddleOCR-VL unavailable (%s) — falling back to Tesseract", exc)
            return await ocr_local.ocr_image(image_bytes=png_bytes, mime="image/png")
    if backend == "tesseract":
        return await ocr_local.ocr_image(image_bytes=png_bytes, mime="image/png")
    # Both "vision" and "mock" go through llm_client.vision_ocr, which itself
    # dispatches on LLM_MODE (anthropic→cloud, mock→placeholder) and refuses
    # confidential levels — a second backstop we never reach for -CONF here.
    return await llm_client.vision_ocr(
        image_bytes=png_bytes,
        mime="image/png",
        security_level=security_level,
    )


# ---------- Opening the file -------------------------------------------------


async def _open(data: bytes, content_type: str, **ask: Any) -> reader.Opened:
    """In a process that holds no key (``backend.reader``): PDFium, the image decoders and
    the XML parser never see a stranger's file inside this one."""
    return await asyncio.to_thread(reader.open_file, data, content_type, url=settings.READER_URL, **ask)


class PageQuality(TypedDict):
    """Per-page extraction quality signal (Q8 — scan-quality surfacing).

    Lets a downstream caller (gateway / frontend) flag a page that came out of
    OCR nearly empty — the classic "the attorney scanned a crooked / blank
    page" failure — without the parser having to make the decision itself.
    """

    page: int  # 0-indexed page number
    source: str  # "text" (born-digital) | "ocr" (scanned)
    char_count: int  # characters extracted for this page
    low_text: bool  # True ⇒ suspiciously little text for the source
    # Coarse 0..1 confidence heuristic. Text-layer pages are 1.0 (the text is
    # stored in the file); OCR pages get a length-derived proxy until a real
    # OCR engine returns per-word confidence (tesseract image_to_data / Vision).
    confidence: float


class ExtractResult(TypedDict):
    pages: list[str]  # extracted text per page (0-indexed)
    page_count: int
    ocr_pages: list[int]  # 0-indexed pages that were routed through OCR
    warnings: list[str]
    char_count: int
    # Aggregate OCR usage so the gateway can record cost in the audit row.
    # All zeros when no page hit the OCR fallback.
    usage: dict
    # Q8 element table: {reference_numeral: best description phrase}, extracted
    # from the joined page text (the "OCR 必跑 → element table" chain). Empty
    # dict when the doc carries no drawing reference numerals or extraction
    # failed — never breaks the upload.
    element_table: dict[int, str]
    # Q8 quality signals (Day 13J). One entry per returned page, same order /
    # indexing as `pages`. Empty list only for a zero-page extraction (which is
    # itself a hard error for PDF; possible for an all-blank DOCX).
    page_quality: list[PageQuality]
    # The recogniser on this machine that read an applicant's pages, or "".
    ocr_engine: str
    # 0-indexed pages whose extraction looks too thin (bad scan / blank page).
    # Subset relationship is NOT guaranteed with ocr_pages: a born-digital page
    # can also be near-empty (e.g. a divider page).
    low_text_pages: list[int]


# ---------- PDF -------------------------------------------------------------

# "1 1 4": three or more single digits one space apart.
_SPACED_DIGITS_RE = re.compile(r"(?<!\d)(?<!\d )\d(?: \d){2,}(?!\d)")
_SOLID_NUMBER_RE = re.compile(r"\d{3,}")
# A run of one- or two-character ASCII tokens one space apart ("O f f i c e",
# "T W2 0 9"). Kerning leaves the odd pair together, hence "or two".
_SPACED_RUN_RE = re.compile(r"(?<![!-~])[!-~]{1,2}(?: [!-~]{1,2})+(?![!-~])")


def _join_run(m: re.Match[str]) -> str:
    tokens = m.group(0).split(" ")
    singles = sum(len(t) == 1 for t in tokens)
    # "as it is" is English, not an artefact. A pair must be two single characters.
    return "".join(tokens) if singles >= (2 if len(tokens) == 2 else 0.7 * len(tokens)) else m.group(0)


def join_spaced_characters(pages: list[str]) -> list[str]:
    """Undo a text-layer artefact: "1 1 4  年 5  月 2 9  日" -> "114 年 5 月 29 日".

    A PDF whose digits and letters are set in a CJK font, a full character wide,
    comes out with a space after every one of them. Read literally it has no
    dates, no claim number above 9, and no phone number for the masking rules to
    catch.

    Only for documents in which such runs outnumber ordinary numbers, so
    "claims 1 2 3" in a normal document is left alone. A real space shows up as
    two spaces there, so numbers and words that belong apart stay apart.
    """
    text = "\n".join(pages)
    spaced = len(_SPACED_DIGITS_RE.findall(text))
    if spaced < 3 or spaced <= len(_SOLID_NUMBER_RE.findall(text)):
        return pages
    out = []
    for page in pages:
        page = _SPACED_RUN_RE.sub(_join_run, page)
        page = re.sub(r"(?<=\d) (?=[\d、，。；）)」】])", "", page)
        page = re.sub(r"(?<=[（(]) (?=\S)|(?<=\S) (?=[)）])", "", page)  # "( 二)"
        page = re.sub(r"(?<=\S) {2,}(?=\S)", " ", page)
        out.append(page)
    return out


# Notices run to a handful of pages; at 1-3 s a page this stays inside the
# gateway's 120 s for one upload.
_MAX_LETTER_SCANS = 12


async def _read_letter_scans(scans: list[tuple[int, reader.Page]], warnings: list[str]) -> tuple[dict[int, str], str]:
    """Pages of an applicant's letter without a text layer -> ({page: text},
    engine). A page that cannot be read here stays empty and is named in
    ``warnings``; it is never handed to any other recogniser."""
    if not scans:
        return {}, ""
    try:
        texts, engine = await asyncio.to_thread(
            lambda: ocr_letter.read_pages([page.gray() for _number, page in scans[:_MAX_LETTER_SCANS]])
        )
    except ocr_letter.LetterOcrError as exc:
        pages = ", ".join(str(number + 1) for number, _page in scans)
        warnings.append(f"page {pages} has no readable text layer (likely a scan) and was not read: {exc}")
        return {}, ""
    if len(scans) > _MAX_LETTER_SCANS:
        warnings.append(f"only the first {_MAX_LETTER_SCANS} scanned pages were read")
    found = {number: text for (number, _page), text in zip(scans, texts, strict=False)}
    warnings.extend(f"page {number + 1} has no readable text" for number, text in found.items() if not text)
    return found, engine


async def extract_photo_text(image: bytes, mime: str) -> ExtractResult:
    """One photographed page of an applicant's letter, read on this machine.

    Raises ValueError for a file that is no image. A machine without a
    recogniser gives an empty page and a warning, like a scan always did."""
    warnings: list[str] = []
    gray = await asyncio.to_thread((await _open(image, mime)).pages[0].gray)
    try:
        pages, engine = await asyncio.to_thread(ocr_letter.read_pages, [gray])
        if not pages[0]:
            warnings.append("no text was found in the photo")
        elif min(gray.shape) < ocr_letter.SMALL_SIDE:
            warnings.append("the photo is small; some characters may be missing or wrong")
    except ocr_letter.LetterOcrError as exc:
        pages, engine = [""], ""
        warnings.append(f"the photo was not read: {exc}")
    quality, low = _build_quality(pages, ["ocr"] * len(pages))
    return ExtractResult(
        pages=pages,
        page_count=len(pages),
        ocr_pages=[0] if pages[0] else [],
        warnings=warnings,
        char_count=sum(len(p) for p in pages),
        usage=_zero_usage(),
        element_table={},
        page_quality=quality,
        ocr_engine=engine,
        low_text_pages=low,
    )


async def extract_pdf_text(
    pdf_bytes: bytes,
    max_pages: int = 100,
    *,
    security_level: str = "public",
    local_only: bool = False,
) -> ExtractResult:
    """Parse a PDF in memory; OCR any page whose text layer is too thin.

    ``local_only``: an applicant's letter. Pages without a text layer go to the
    recogniser on this machine (``ocr_letter``) and never to ``_ocr_page``, whose
    backends include a cloud model. Without a recogniser the page stays empty and
    a warning says so.

    Raises:
        ValueError       — bytes are not a valid PDF, are empty or damaged, take
                           more time or memory than a page should, the document
                           has zero pages, or the page count exceeds the hard
                           `MAX_PDF_PAGES` ceiling. Each is a clear, testable
                           error — never a crash or a silent empty result.
        PermissionError  — PDF is password-protected / encrypted.
        RuntimeError     — an OCR backend call failed.

    The per-call `max_pages` cap is enforced as *truncation-with-warning*:
    pages beyond the cap are dropped and a warning recorded. We do NOT 413
    here — that's the gateway's job (bandwidth) vs. ours (compute). The
    separate `settings.MAX_PDF_PAGES` is an absolute upper bound: a document
    with more pages than that is refused outright as a likely malformed /
    zip-bomb payload.
    """
    warnings: list[str] = []
    pages_text: list[str] = []
    ocr_page_indices: list[int] = []
    page_sources: list[str] = []  # "text" | "ocr", same order as pages_text

    # Defense-in-depth (invariant #7 / Q15): for a confidential/top_secret doc
    # we must guarantee on-prem OCR. Validate the backend choice up-front —
    # before reading any page — so a misconfigured caller is refused even if
    # the PDF happens to have a full text layer (the policy is about *capability*
    # to keep the doc local, not just the pages that need OCR today).
    if _is_confidential(security_level) and not local_only:
        _resolve_ocr_backend(security_level)  # raises if not tesseract

    if not pdf_bytes:
        raise ValueError("empty PDF bytes")
    opened = await _open(
        pdf_bytes,
        reader.PDF,
        pages=max_pages,
        thin=settings.MIN_CHARS_PER_PAGE_FOR_TEXT,
        pictures=_MAX_LETTER_SCANS if local_only else max_pages,
        most=settings.MAX_PDF_PAGES,
    )

    # A structurally valid container without a page tree. Refuse loudly rather than
    # returning an empty result that a caller would mistake for "nothing to say".
    if opened.total <= 0:
        raise ValueError(
            "PDF has zero pages — the file is empty, corrupt, or not a "
            "real PDF despite its header."
        )
    # Absolute ceiling, independent of the per-call cap: a document that claims
    # millions of pages is almost certainly malformed or hostile.
    if opened.total > settings.MAX_PDF_PAGES:
        raise ValueError(
            f"PDF declares {opened.total} pages, exceeding the hard cap of "
            f"{settings.MAX_PDF_PAGES} (MAX_PDF_PAGES). Refusing as a "
            "likely malformed or hostile document."
        )
    if opened.total > max_pages:
        warnings.append(f"PDF has {opened.total} pages; truncated to first {max_pages}.")

    # Pages with a text layer are done. The others were drawn, at 200 dpi, for a recogniser.
    letter_scans: list[tuple[int, reader.Page]] = []
    ocr_jobs: list[tuple[int, reader.Page]] = []
    for page_idx, page in enumerate(opened.pages):
        scan = len(page.text) < settings.MIN_CHARS_PER_PAGE_FOR_TEXT
        if scan:
            (letter_scans if local_only else ocr_jobs).append((page_idx, page))
        pages_text.append("" if scan and not local_only else page.text)
        page_sources.append("ocr" if scan and not local_only else "text")

    # Bounded concurrency: a cap of 4 keeps us under Anthropic per-key rate
    # limits during a 50-page scanned PDF burst.
    usage_totals = _zero_usage()
    if ocr_jobs:
        ocr_page_indices = [idx for idx, _ in ocr_jobs]
        sem = asyncio.Semaphore(max(1, settings.OCR_PARALLELISM))

        async def _ocr_one(page_idx: int, page: reader.Page) -> tuple[int, str, dict]:
            async with sem:
                png = await asyncio.to_thread(lambda: ocr_letter.as_png(page.gray()))
                text, usage = await _ocr_page(png, security_level=security_level)
                return page_idx, text, usage

        results = await asyncio.gather(
            *(_ocr_one(idx, page) for idx, page in ocr_jobs),
            return_exceptions=True,
        )
        for r in results:
            if isinstance(r, BaseException):
                # Surface as RuntimeError so the gateway returns 5xx; the
                # alternative — swallowing the error and returning a blank
                # page — would silently lose evidence in a legal workflow.
                raise RuntimeError(f"vision_ocr failed for a page: {r}") from r
            page_idx, text, usage = r
            pages_text[page_idx] = text
            _add_usage(usage_totals, usage)

    recognised, ocr_engine = await _read_letter_scans(letter_scans, warnings)
    for page_idx, text in recognised.items():
        if len(text) > len(pages_text[page_idx]):
            pages_text[page_idx] = text
            page_sources[page_idx] = "ocr"
            ocr_page_indices.append(page_idx)

    pages_text = join_spaced_characters(pages_text)
    char_count = sum(len(p) for p in pages_text)

    page_quality, low_text_pages = _build_quality(pages_text, page_sources)

    # Document-level scan warning: if a large fraction of pages needed OCR the
    # document is effectively a scan, and the caller may want to set lower
    # expectations on extraction fidelity / element-table completeness.
    if ocr_page_indices:
        ratio = len(ocr_page_indices) / len(pages_text)
        if ratio >= settings.OCR_SCANNED_DOC_WARN_RATIO:
            warnings.append(
                f"{len(ocr_page_indices)}/{len(pages_text)} pages required OCR "
                f"({ratio:.0%}); document is likely a scan — extraction quality "
                "may be degraded."
            )
    if low_text_pages:
        warnings.append(f"low-text pages detected (possible bad/blank scan): {low_text_pages}")

    return ExtractResult(
        pages=pages_text,
        page_count=len(pages_text),
        ocr_pages=ocr_page_indices,
        warnings=warnings,
        char_count=char_count,
        usage=usage_totals,
        element_table=_safe_element_table(pages_text),
        page_quality=page_quality,
        ocr_engine=ocr_engine if ocr_page_indices else "",
        low_text_pages=low_text_pages,
    )


# ---------- DOCX ------------------------------------------------------------


async def extract_docx_text(docx_bytes: bytes) -> ExtractResult:
    """Parse a DOCX in memory.

    DOCX has no real "page" concept (pagination is decided by the renderer),
    so we treat each paragraph as one logical "page" purely so the response
    shape matches the PDF extractor. The frontend then re-joins everything
    with the same page-break separator.

    OCR is never used here — DOCX is by definition a text format. If it
    contains images, those are intentionally left to the attorney to handle
    manually (Vision OCR on every embedded image would explode cost without
    a clear win).
    """
    if not docx_bytes:
        raise ValueError("empty DOCX bytes")
    paragraphs = [page.text for page in (await _open(docx_bytes, reader.DOCX)).pages]
    char_count = sum(len(p) for p in paragraphs)

    # Every DOCX "page" is a text paragraph (source="text"); OCR never runs.
    page_quality, low_text_pages = _build_quality(paragraphs, ["text"] * len(paragraphs))

    return ExtractResult(
        pages=paragraphs,
        page_count=len(paragraphs),
        ocr_pages=[],
        warnings=[],
        char_count=char_count,
        usage=_zero_usage(),
        element_table=_safe_element_table(paragraphs),
        page_quality=page_quality,
        ocr_engine="",
        low_text_pages=low_text_pages,
    )


# ---------- Q8 element table -----------------------------------------------


def _safe_element_table(pages: list[str]) -> dict[int, str]:
    """Run the Q8 reference-numeral extractor over the joined page text.

    Defensive by contract: a failed or empty extraction returns {} and never
    propagates — the element table is a value-add over the extracted text, not
    a hard dependency of the upload. Numerals are stringified would-be-int keys
    so the result is JSON-clean (FastAPI serialises int keys to strings anyway,
    but we keep the int→str mapping explicit so the gateway field is stable).
    """
    try:
        from backend.ai_engine.element_table import extract_element_table

        joined = "\n".join(p for p in pages if p)
        if not joined.strip():
            return {}
        return extract_element_table(joined)
    except Exception as exc:  # never let element-table extraction break upload
        logger.warning("element-table extraction failed; returning empty: %s", exc)
        return {}


# ---------- Q8 per-page quality signals ------------------------------------


def _build_quality(pages: list[str], sources: list[str]) -> tuple[list[PageQuality], list[int]]:
    """Compute the per-page quality signal + the low-text-page index list.

    `sources[i]` is "text" (born-digital text layer) or "ocr" (scanned page
    that went through an OCR backend). The two lists are positional — caller
    guarantees `len(sources) == len(pages)` (asserted defensively).

    Heuristics (deliberately simple; replace with real OCR per-word confidence
    when tesseract `image_to_data` / Claude-Vision structured output lands):
      - text-layer page  → confidence 1.0 (the text is stored in the file).
      - ocr page         → confidence scales with extracted length, capped at
                           0.95 since OCR is never certain; an empty/near-empty
                           OCR page lands near 0 and is flagged low_text.
      - low_text is true when an OCR page came back under
        OCR_LOW_TEXT_WARN_CHARS chars — the bad/blank-scan signal a downstream
        caller surfaces to the attorney. Born-digital pages are not flagged
        (a legitimately short divider page is not a scan failure).
    """
    if len(sources) != len(pages):  # pragma: no cover — internal invariant
        # Be forgiving rather than crash the whole upload: pad with "text".
        sources = (sources + ["text"] * len(pages))[: len(pages)]

    warn_chars = settings.OCR_LOW_TEXT_WARN_CHARS
    quality: list[PageQuality] = []
    low_text_pages: list[int] = []

    for idx, (text, source) in enumerate(zip(pages, sources, strict=True)):
        n = len(text)
        if source == "ocr":
            low = n < warn_chars
            # Length-derived proxy: 0 chars → 0.0, ramps to a 0.95 ceiling by
            # ~400 chars. Keeps the signal monotone without pretending an OCR
            # page is ever perfectly trustworthy.
            confidence = 0.0 if n == 0 else min(0.95, 0.3 + n / 400.0 * 0.65)
        else:  # text layer
            low = False
            confidence = 1.0
        if low:
            low_text_pages.append(idx)
        quality.append(
            PageQuality(
                page=idx,
                source=source,
                char_count=n,
                low_text=low,
                confidence=round(confidence, 3),
            )
        )

    return quality, low_text_pages


# ---------- usage aggregation helpers --------------------------------------


def _zero_usage() -> dict:
    return {
        "input_tokens": 0,
        "output_tokens": 0,
        "cache_read_input_tokens": 0,
        "cache_creation_input_tokens": 0,
        "estimated_cost_usd": 0.0,
    }


def _add_usage(into: dict, frm: dict) -> None:
    for key in (
        "input_tokens",
        "output_tokens",
        "cache_read_input_tokens",
        "cache_creation_input_tokens",
    ):
        into[key] = int(into.get(key, 0)) + int(frm.get(key, 0) or 0)
    into["estimated_cost_usd"] = float(into.get("estimated_cost_usd", 0.0)) + float(
        frm.get("estimated_cost_usd", 0.0) or 0.0
    )
