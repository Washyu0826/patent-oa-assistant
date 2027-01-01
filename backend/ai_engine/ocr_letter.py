"""Read a photographed or scanned letter on this machine, or not at all.

The applicant's side of text recognition. It is kept apart from
``pdf_parser._ocr_page`` on purpose: that router can end at a cloud model
(OCR_BACKEND=vision), this one has no branch that leaves the computer — an
applicant's letter is confidential whatever the settings say (invariant #7).

Order: the recogniser built into Windows, then Tesseract when it is installed
(APPLICANT_OCR). Both are fed through a pipe and answer through a pipe: nothing
is written to disk, the photo and its text live only in the request. (That is why
Tesseract is not called through pytesseract, which goes by way of temporary
files.)
"""

from __future__ import annotations

import io
import logging
import shutil
import struct
import subprocess

import numpy as np
from PIL import Image

from backend.ai_engine import ocr_windows
from backend.ai_engine.ocr_text import letter_text, plain_to_page
from backend.shared.config import settings

logger = logging.getLogger(__name__)

IMAGE_MIMES = frozenset({"image/jpeg", "image/png"})
# Below this an A4 page has fewer than 20 pixels per character and the recogniser
# starts to drop some (messengers shrink photos to about this size).
SMALL_SIDE = 1200
_TESSERACT_TIMEOUT_SEC = 60
TESSERACT_SWITCHES: tuple[str, ...] = ()


class LetterOcrError(RuntimeError):
    """The letter could not be read on this machine. The message says why and
    never quotes the letter; the applicant is asked to paste the text instead."""


def engine() -> str | None:
    """The recogniser this machine will use, or None."""
    wanted = settings.APPLICANT_OCR
    if wanted in ("auto", "windows") and ocr_windows.is_available():
        return ocr_windows.ENGINE
    if wanted in ("auto", "tesseract") and shutil.which("tesseract"):
        return "tesseract"
    return None


def as_png(gray: np.ndarray) -> bytes:
    """For a recogniser that wants a file."""
    out = io.BytesIO()
    Image.fromarray(gray).save(out, "PNG")
    return out.getvalue()


def _tesseract(gray: np.ndarray) -> str:
    done = subprocess.run(  # fixed program and arguments, the letter on stdin
        [str(shutil.which("tesseract")), "stdin", "stdout", "-l", settings.OCR_TESSERACT_LANG, *TESSERACT_SWITCHES],
        input=as_png(gray),
        capture_output=True,
        timeout=_TESSERACT_TIMEOUT_SEC,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        check=True,
    )
    return done.stdout.decode("utf-8", errors="replace")


# --------------------------------------------------------------------------- #
# The picture: evenly lit, sharp
# --------------------------------------------------------------------------- #


def _mean(a: np.ndarray, r: int) -> np.ndarray:
    """Mean over a (2r+1) square, by summed areas."""
    n = 2 * r + 1
    s = np.pad(a, ((r + 1, r), (r + 1, r)), mode="edge").astype(np.float64).cumsum(0).cumsum(1)
    return ((s[n:, n:] - s[:-n, n:] - s[n:, :-n] + s[:-n, :-n]) / (n * n)).astype(np.float32)


def _even_light(a: np.ndarray, cell: int = 16) -> np.ndarray:
    """Divide by the paper's own brightness: a photo taken in a dim room, or
    with the hand's shadow on it, becomes dark letters on white."""
    h, w = a.shape
    rows, cols = h // cell, w // cell
    if min(rows, cols) < 4:
        return a
    blocks = a[: rows * cell, : cols * cell].reshape(rows, cell, cols, cell).transpose(0, 2, 1, 3)
    paper = _mean(np.percentile(blocks.reshape(rows, cols, -1), 90, axis=2).astype(np.float32), 3)
    y = np.clip((np.arange(h) + 0.5) / cell - 0.5, 0, rows - 1)
    x = np.clip((np.arange(w) + 0.5) / cell - 0.5, 0, cols - 1)
    y0, x0 = y.astype(int), x.astype(int)
    y1, x1 = np.minimum(y0 + 1, rows - 1), np.minimum(x0 + 1, cols - 1)
    fy, fx = (y - y0).astype(np.float32)[:, None], (x - x0).astype(np.float32)[None, :]
    top = paper[y0][:, x0] * (1 - fx) + paper[y0][:, x1] * fx
    low = paper[y1][:, x0] * (1 - fx) + paper[y1][:, x1] * fx
    ratio = a / np.maximum(top * (1 - fy) + low * fy, 8)
    ink = float(np.percentile(ratio[::4, ::4], 1))
    return np.clip((ratio - ink) / max(0.92 - ink, 0.05), 0, 1) * 255


def _bmp(a: np.ndarray) -> bytes:
    """8-bit gray BMP: no compression to wait for, and Windows reads it."""
    h, w = a.shape
    padded = np.pad(a, ((0, 0), (0, -w % 4)))[::-1].tobytes()
    palette = np.repeat(np.arange(256, dtype=np.uint8), 4).reshape(256, 4)
    palette[:, 3] = 0
    offset = 14 + 40 + 1024
    return (
        struct.pack("<2sIHHI", b"BM", offset + len(padded), 0, 0, offset)
        + struct.pack("<IiiHHIIiiII", 40, w, h, 1, 8, 0, len(padded), 0, 0, 256, 0)
        + palette.tobytes()
        + padded
    )


def _prepared(gray: np.ndarray) -> np.ndarray:
    """Measured on simulated phone photos: sharpening lifts every one of them,
    evening out the light helps only the dark ones and costs the others."""
    dark = float(np.percentile(gray[::8, ::8], 90)) < 150
    a = _even_light(gray) if dark else gray.astype(np.float32)
    soft = _mean(a, 1 if min(a.shape) < 1200 else 2)
    return np.clip(a + 1.2 * (a - soft), 0, 255).astype(np.uint8)


# --------------------------------------------------------------------------- #
# The reading
# --------------------------------------------------------------------------- #


def read_pages(grays: list[np.ndarray]) -> tuple[list[str], str]:
    """Photographed or scanned pages, upright, one byte a pixel -> (texts, engine).
    Blocking; call it from a worker thread."""
    name = engine()
    if name is None:
        raise LetterOcrError("this machine has no text recognition for Traditional Chinese")
    prepared = [_prepared(g) for g in grays]
    try:
        if name == ocr_windows.ENGINE:
            images = [_bmp(p) for p in prepared]
            try:
                pages = ocr_windows.read_images(images)
            except ocr_windows.WindowsOcrError:
                # The images were decoded here already, so this is the machine
                # being short of memory or slow to start: one more try.
                pages = ocr_windows.read_images(images)
        else:
            pages = [plain_to_page(_tesseract(p)) for p in prepared]
    except (RuntimeError, OSError, subprocess.SubprocessError) as exc:
        # The reason only: neither engine's message contains recognised text.
        logger.warning("letter could not be read by %s: %s", name, exc.__class__.__name__)
        raise LetterOcrError(
            str(exc) if isinstance(exc, ocr_windows.WindowsOcrError) else "text recognition failed"
        ) from None
    return letter_text(pages), name
