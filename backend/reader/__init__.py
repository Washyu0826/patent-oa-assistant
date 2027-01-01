"""Asks another process to open a file from outside, and believes its answer only as far as it
is text and pixels of the promised size.

One process for every file (``opener``). With ``READER_URL`` it runs in a container of its
own, which has no key, no data and no way out of the computer (``backend.reader.main``); without,
it is a child of this process.
"""

from __future__ import annotations

import io
import json
import logging
import os
import subprocess
import sys
import threading
import time
import zlib
from pathlib import Path
from typing import NamedTuple

import httpx
import numpy as np

from backend.reader.opener import MAX_PHOTO_PIXELS, hide

logger = logging.getLogger(__name__)

SECONDS = 15  # and one more for each picture it may draw
MAX_ANSWER = 256 * 1024 * 1024
MAX_PAGES = 100_000  # a paragraph of a Word file counts as one
PDF, DOCX = "application/pdf", "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
KINDS = {PDF: "pdf", "image/jpeg": "jpeg", "image/png": "png", DOCX: "docx"}
_PROGRAM = Path(__file__).with_name("opener.py")
# Each may take a gigabyte.
_AT_ONCE = threading.BoundedSemaphore(2)


_BROKEN = "the file could not be read: it is damaged, or needs too much time or memory"


class Page(NamedTuple):
    text: str
    height: int = 0
    width: int = 0
    packed: bytes = b""  # its picture, if one was drawn

    def gray(self) -> np.ndarray:
        """The picture, one byte a pixel. Unpacks to the promised size or not at all."""
        size = self.height * self.width
        try:
            pixels = zlib.decompressobj().decompress(self.packed, size)
        except zlib.error:
            pixels = b""
        if not size or len(pixels) != size:
            raise ValueError(_BROKEN)
        return np.frombuffer(pixels, np.uint8).reshape(self.height, self.width)


class Opened(NamedTuple):
    total: int  # pages the document says it has
    pages: list[Page]


class PasswordNeeded(PermissionError):
    pass


def _environment() -> dict[str, str]:
    """No key, no address, no setting: only what Windows needs to start a program."""
    kept = {name: os.environ[name] for name in ("SYSTEMROOT",) if name in os.environ}
    return {**kept, "OPENBLAS_NUM_THREADS": "1"}


def _capped(chunks, most: int = MAX_ANSWER) -> bytes:
    got = bytearray()
    for chunk in chunks:
        got += chunk
        if len(got) > most:
            raise ValueError("the file unpacks to more than this program reads")
    return bytes(got)


def run(data: bytes, ask: str, program: Path = _PROGRAM) -> bytes:
    """The answer of a process of its own, however it ended."""
    seconds = SECONDS + min(int(json.loads(ask)["pictures"]), 100)
    hide()  # this process has keys, and the one it starts belongs to the same user
    with _AT_ONCE:
        started = time.monotonic()
        child = subprocess.Popen(
            [sys.executable, "-I", "-X", "utf8", str(program), ask],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,  # a library's complaint may quote the file
            env=_environment(),
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        alarm = threading.Timer(seconds, child.kill)
        alarm.start()
        try:
            try:
                child.stdin.write(data)
                child.stdin.close()
            except OSError:
                pass  # it ended before it had read everything; its answer says why, or is missing
            answer = _capped(iter(lambda: child.stdout.read(1 << 20), b""))
        finally:
            alarm.cancel()
            child.kill()
            child.wait()
            child.stdout.close()
        if child.returncode:
            logger.warning("the reader ended with %s after %.1f s", child.returncode, time.monotonic() - started)
        return answer


def _ask_container(url: str, data: bytes, ask: str) -> bytes:
    with httpx.stream(
        "POST", f"{url.rstrip('/')}/open", content=data, headers={"X-Ask": ask}, timeout=110
    ) as reply:
        reply.raise_for_status()
        return _capped(reply.iter_raw(1 << 20))


def understand(answer: bytes, pictures: int) -> Opened:
    """Nothing in ``answer`` is trusted: the process that wrote it had the file inside."""
    try:
        opened = _pages(io.BytesIO(answer), pictures)
    except (LookupError, TypeError, OverflowError, RecursionError, json.JSONDecodeError, UnicodeDecodeError):
        opened = None
    if opened is None:
        raise ValueError(_BROKEN)
    return opened


def _pages(stream: io.BytesIO, pictures: int) -> Opened | None:
    total, pages = 0, []
    while len(pages) < MAX_PAGES and (line := stream.readline()):
        said = json.loads(line)
        if "refused" in said:
            if said["refused"] == "password":
                raise PasswordNeeded("PDF is password-protected. Decrypt before uploading.")
            raise ValueError(str(said["refused"])[:300])
        if "done" in said:
            return Opened(total or len(pages), pages)
        if "total" in said:
            total = int(said["total"])
            continue
        text, picture = str(said["text"]), stream.read(int(said.get("bytes", 0)))
        if not picture:
            pages.append(Page(text))
            continue
        pictures -= 1
        height, width = int(said["height"]), int(said["width"])
        if pictures < 0 or min(height, width) < 1 or height * width > MAX_PHOTO_PIXELS:
            return None
        pages.append(Page(text, height, width, picture))
    return None  # no "done": it was stopped, or fell over


def open_file(
    data: bytes,
    content_type: str,
    *,
    pages: int = 1,
    pictures: int = 1,
    thin: int = 1,
    most: int = 1,
    url: str = "",
) -> Opened:
    """Blocking; call it from a worker thread. ValueError for a file that cannot be read,
    PasswordNeeded for one that is locked."""
    ask = json.dumps({"kind": KINDS[content_type], "pages": pages, "pictures": pictures, "thin": thin, "most": most})
    return understand(_ask_container(url, data, ask) if url else run(data, ask), pictures)
