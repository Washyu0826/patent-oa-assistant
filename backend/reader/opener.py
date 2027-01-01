"""Opens one file from outside: in goes what a stranger wrote, out come plain text and pixels.

PDFium, the image decoders and the XML parser are large C programs, and a crafted file can
take them over. So they run here, in a process of their own for every file, started without a
key in its environment. Before it looks at the file it locks itself in (``lock``): a ceiling on
memory, no other program, and on Linux no file and no connection can be opened any more.
Whoever takes it over holds the file they sent and nothing else.

    python -I opener.py '{"kind": "pdf", "pages": 100, "pictures": 12, "thin": 30}' < file > answer

The answer is a row of lines of JSON, one for each page; a page with a picture says how many
``bytes`` of it follow: one byte a pixel, packed with zlib, so that whoever asked needs no
decoder of pictures. The last line is ``{"done": true}``: an answer without it was cut short.
This file imports nothing of the program, so that it runs without the program's settings.
"""

from __future__ import annotations

import contextlib
import io
import json
import math
import struct
import sys
import zlib
from collections.abc import Iterator
from typing import Any

MEMORY = 1024**3
# A3 at 200 dpi. A page may declare itself 200 inches wide: a PDF of 330 bytes took
# 360 MB. Real ones do it too, when a scanner writes one point for one pixel; such a
# page keeps the resolution it was scanned with.
MAX_PAGE_PIXELS = 8_000_000
# 12 MP phone photos are 12e6 and an A3 scan at 400 dpi 31e6. Read from the
# header, before the pixels are unpacked.
MAX_PHOTO_PIXELS = 50_000_000
_MAGIC = {"jpeg": b"\xff\xd8\xff", "png": b"\x89PNG\r\n\x1a\n"}


class Refused(Exception):
    """The file is not what it says it is."""


def _picture(text: str, gray: Any) -> tuple[dict, bytes]:
    return {"text": text, "width": gray.shape[1], "height": gray.shape[0]}, zlib.compress(gray.tobytes(), 1)


# ---------------------------------------------------------------------------
# PDF
# ---------------------------------------------------------------------------


def _page_text(page: Any) -> str:
    textpage = page.get_textpage()
    try:
        # U+FFFE: a hyphen at the end of a line, as PDFium marks it.
        return textpage.get_text_bounded().replace("\r\n", "\n").replace("\ufffe", "-").strip()
    finally:
        textpage.close()


def _drawn(page: Any, text: str) -> tuple[dict, bytes]:
    """200 dpi, white where the page is empty."""
    width, height = page.get_size()
    bitmap = page.render(scale=min(200 / 72, math.sqrt(MAX_PAGE_PIXELS / (width * height))), grayscale=True)
    try:
        return _picture(text, bitmap.to_numpy())
    finally:
        bitmap.close()


def pdf(data: bytes, ask: dict) -> Iterator[tuple[dict, bytes]]:
    """``pages``: read no more than these; ``thin``: a page with less text than this is a
    picture; ``pictures``: draw no more than these; ``most``: refuse a longer document."""
    import pypdfium2 as pdfium

    try:
        doc = pdfium.PdfDocument(data)
    except pdfium.PdfiumError as exc:
        locked = exc.err_code == pdfium.raw.FPDF_ERR_PASSWORD
        raise Refused("password" if locked else f"not a valid PDF: {exc}") from exc
    with contextlib.closing(doc):
        total = len(doc)
        yield {"total": total}, b""
        if total > ask.get("most", total):
            return
        drawn = 0
        for number in range(min(total, ask["pages"])):
            page = doc[number]
            text = _page_text(page)
            if len(text) >= ask["thin"] or drawn >= ask["pictures"]:
                yield {"text": text}, b""
                continue
            drawn += 1
            yield _drawn(page, text)


# ---------------------------------------------------------------------------
# Photo
# ---------------------------------------------------------------------------


def _exif_orientation(app1: bytes) -> int:
    """Tag 0x0112 of the first directory, or 1. Phones store the sensor's picture
    and only note here which way up it belongs."""
    tiff = app1[6:]
    order = {b"II": "<", b"MM": ">"}.get(tiff[:2])
    if order is None or len(tiff) < 10:
        return 1
    at = struct.unpack_from(order + "I", tiff, 4)[0]
    if at + 2 > len(tiff):
        return 1
    for n in range(min(struct.unpack_from(order + "H", tiff, at)[0], 64)):
        entry = at + 2 + 12 * n
        if entry + 12 > len(tiff):
            break
        if struct.unpack_from(order + "H", tiff, entry)[0] == 0x0112:
            value = struct.unpack_from(order + "H", tiff, entry + 8)[0]
            return value if 1 <= value <= 8 else 1
    return 1


def _header(image: bytes, kind: str) -> tuple[int, int, int]:
    """(width, height, orientation) from the file's own header."""
    if kind == "png":
        return *struct.unpack_from(">II", image, 16), 1
    orientation, at = 1, 2
    while at + 9 < len(image):
        if image[at] != 0xFF:
            break
        marker = image[at + 1]
        if marker == 0xFF:  # padding
            at += 1
            continue
        size = struct.unpack_from(">H", image, at + 2)[0]
        if marker == 0xE1 and image[at + 4 : at + 10] == b"Exif" + bytes(2):
            orientation = _exif_orientation(image[at + 4 : at + 2 + size])
        if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
            height, width = struct.unpack_from(">HH", image, at + 5)
            return width, height, orientation
        at += 2 + size
    raise Refused("the image could not be opened")


def upright(gray: Any, orientation: int) -> Any:
    """Apply a camera's EXIF orientation (1-8)."""
    import numpy as np

    if orientation in (2, 4, 5, 7):  # mirrored variants
        gray = gray[:, ::-1]
        orientation = {2: 1, 4: 3, 5: 8, 7: 6}[orientation]
    return np.rot90(gray, {3: 2, 6: -1, 8: 1}.get(orientation, 0))


def photo(image: bytes, ask: dict) -> Iterator[tuple[dict, bytes]]:
    import numpy as np
    from PIL import Image

    kind = ask["kind"]
    if not image.startswith(_MAGIC[kind]):
        raise Refused("the file is not a JPEG or PNG image")
    try:
        width, height, orientation = _header(image, kind)
        if width * height > MAX_PHOTO_PIXELS:
            raise Refused("the image is too large")
        with Image.open(io.BytesIO(image), formats=("JPEG", "PNG")) as im:
            if im.mode.startswith("I"):  # 16 bits a pixel
                gray = (np.asarray(im) >> 8).astype(np.uint8)
            elif im.has_transparency_data:  # a screenshot: what is see-through is paper
                page = Image.new("RGBA", im.size, "white")
                page.alpha_composite(im.convert("RGBA"))
                gray = np.asarray(page.convert("L"))
            else:
                gray = np.asarray(im.convert("L"))
    except (Refused, MemoryError):
        raise
    except Exception as exc:  # noqa: BLE001 — whatever a decoder raises on a broken file
        raise Refused("the image could not be opened") from exc
    yield _picture("", upright(gray, orientation))


# ---------------------------------------------------------------------------
# Word
# ---------------------------------------------------------------------------


def docx(data: bytes, _ask: dict) -> Iterator[tuple[dict, bytes]]:
    """Every paragraph is a page: Word has none until it is printed."""
    from docx import Document

    try:
        doc = Document(io.BytesIO(data))
    except MemoryError:
        raise
    except Exception as exc:  # noqa: BLE001 — zip, XML and package errors of four libraries
        raise Refused(f"not a valid DOCX: {exc}") from exc
    paragraphs = [p.text for p in doc.paragraphs if p.text.strip()]
    if not paragraphs:  # some templates put the whole text into one table
        cells = (cell for table in doc.tables for row in table.rows for cell in row.cells)
        paragraphs = [p.text for cell in cells for p in cell.paragraphs if p.text.strip()]
    for text in paragraphs:
        yield {"text": text}, b""


OPENERS = {"pdf": pdf, "jpeg": photo, "png": photo, "docx": docx}


# ---------------------------------------------------------------------------
# Locking itself in
# ---------------------------------------------------------------------------


# One page with one letter on it. PDFium finds the objects without a table of contents.
_ONE_LETTER = b"""%PDF-1.4
1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj
2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj
3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 72 72]/Contents 4 0 R/Resources<</Font<</F 5 0 R>>>>>>endobj
4 0 obj<</Length 28>>stream
BT /F 9 Tf 9 9 Td (a) Tj ET
endstream endobj
5 0 obj<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>endobj
trailer<</Root 1 0 R>>
"""


def _warm_up(ask: dict) -> None:
    """Open a harmless file of the same kind first: whatever the libraries load on their
    first use has to be loaded before ``lock``. So it has on it what makes them load
    something: a letter on the page, and on the photo what a phone adds to one, which way
    up it is and a second picture."""
    out, kind = io.BytesIO(), ask["kind"]
    if kind == "docx":
        from docx import Document

        blank = Document()
        blank.add_paragraph("a")
        blank.save(out)
        "".encode("cp437")  # what a ZIP made by Word calls its names
    elif kind == "pdf":
        out.write(_ONE_LETTER)
        ask = {**ask, "pages": 1, "pictures": 1, "thin": 2}  # read and drawn
    else:
        from PIL import Image

        blank, notes = Image.new("L", (8, 8)), Image.Exif()
        notes[0x0112] = 6
        if kind == "jpeg":
            blank.save(out, "MPO", save_all=True, append_images=[blank], exif=notes)
        else:
            blank.save(out, "PNG", exif=notes)
    for _ in OPENERS[kind](out.getvalue(), ask):
        pass


def hide() -> None:
    """No other process of the same user may look into this one (Linux)."""
    if sys.platform == "linux":
        import ctypes

        ctypes.CDLL(None).prctl(4, 0, 0, 0, 0)  # PR_SET_DUMPABLE


def _lock_linux(memory: int) -> None:
    import resource

    hide()
    with open("/proc/self/statm") as f:
        used = int(f.read().split()[0]) * resource.getpagesize()
    for what, most in (
        (resource.RLIMIT_AS, used + memory),
        (resource.RLIMIT_CORE, 0),
        (resource.RLIMIT_NPROC, 0),
        # Highest number a new file or connection may get, plus one: none. The three open
        # ones (file in, answer out, nothing) stay.
        (resource.RLIMIT_NOFILE, 0),
    ):
        resource.setrlimit(what, (most, most))


def _lock_windows(memory: int) -> None:
    import ctypes
    from ctypes import wintypes

    class Basic(ctypes.Structure):
        _fields_ = [
            ("PerProcessUserTimeLimit", ctypes.c_int64),
            ("PerJobUserTimeLimit", ctypes.c_int64),
            ("LimitFlags", wintypes.DWORD),
            ("MinimumWorkingSetSize", ctypes.c_size_t),
            ("MaximumWorkingSetSize", ctypes.c_size_t),
            ("ActiveProcessLimit", wintypes.DWORD),
            ("Affinity", ctypes.c_size_t),
            ("PriorityClass", wintypes.DWORD),
            ("SchedulingClass", wintypes.DWORD),
        ]

    class Extended(ctypes.Structure):
        _fields_ = [
            ("Basic", Basic),
            ("IoInfo", ctypes.c_uint64 * 6),
            ("ProcessMemoryLimit", ctypes.c_size_t),
            ("JobMemoryLimit", ctypes.c_size_t),
            ("PeakProcessMemoryUsed", ctypes.c_size_t),
            ("PeakJobMemoryUsed", ctypes.c_size_t),
        ]

    active_process, process_memory, die_on_exception = 0x8, 0x100, 0x400
    limits = Extended(ProcessMemoryLimit=memory)
    limits.Basic.LimitFlags = active_process | process_memory | die_on_exception
    limits.Basic.ActiveProcessLimit = 1
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateJobObjectW.restype = wintypes.HANDLE
    kernel32.GetCurrentProcess.restype = wintypes.HANDLE
    kernel32.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    kernel32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    job = kernel32.CreateJobObjectW(None, None)
    if not (
        job
        and kernel32.SetInformationJobObject(job, 9, ctypes.byref(limits), ctypes.sizeof(limits))
        and kernel32.AssignProcessToJobObject(job, kernel32.GetCurrentProcess())
    ):
        raise ctypes.WinError(ctypes.get_last_error())


def lock(memory: int = MEMORY) -> None:
    """From here on this process can compute and answer. It cannot start a program; on Linux
    it cannot open a file or a connection either. Windows has no such switch without an
    administrator, so there it still could."""
    if sys.platform == "win32":
        _lock_windows(memory)
    elif sys.platform == "linux":
        _lock_linux(memory)


def main() -> None:
    ask = json.loads(sys.argv[1])
    data = sys.stdin.buffer.read()
    _warm_up(ask)
    lock()
    out = sys.stdout.buffer

    def say(line: dict) -> None:
        out.write(json.dumps(line).encode() + b"\n")

    try:
        for line, picture in OPENERS[ask["kind"]](data, ask):
            say({**line, "bytes": len(picture)} if picture else line)
            out.write(picture)
        say({"done": True})
    except Refused as exc:
        say({"refused": str(exc)})
    out.flush()


if __name__ == "__main__":
    main()
