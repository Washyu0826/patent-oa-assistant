"""Do the official pages still say what the applicant's page tells people?

data/official_sources.json: every rule and form the page rests on, with the words that have
to stand on the official page. A rule that was changed, or a form that moved, shows here
before an applicant meets it.

    python scripts/check_official_sources.py     0: all as they were read; 1: look again

It reads public pages of the patent office and of the law database, one after the other.
"""

from __future__ import annotations

import html
import json
import re
import sys
import time
import unicodedata
from pathlib import Path

import httpx

SOURCES = Path(__file__).resolve().parents[1] / "data" / "official_sources.json"


def words(content: bytes) -> str:
    """The text of a page or a PDF, without the spaces that layout puts into it."""
    if content.startswith(b"%PDF"):
        import pypdfium2 as pdfium

        text = "".join(page.get_textpage().get_text_range() for page in pdfium.PdfDocument(content))
    else:
        text = re.sub(r"(?s)<(script|style)\b.*?</\1>|<[^>]+>", " ", content.decode("utf-8", "replace"))
    return "".join(unicodedata.normalize("NFKC", html.unescape(text)).split())


def missing(sources: list[dict], fetch) -> list[tuple[dict, str]]:
    """``(source, why)`` for each that no longer says it. ``fetch(url) -> bytes``."""
    out, seen = [], {}
    for source in sources:
        url = source["url"]
        try:
            if url not in seen:
                seen[url] = words(fetch(url))
            if "".join(unicodedata.normalize("NFKC", source["says"]).split()) not in seen[url]:
                out.append((source, "the page no longer says it"))
        except Exception as e:  # noqa: BLE001 - a page that cannot be read is one to look at
            out.append((source, f"not read: {e}"))
    return out


def _get(url: str) -> bytes:
    time.sleep(1)
    answer = httpx.get(url, timeout=60, follow_redirects=True, headers={"User-Agent": "Mozilla/5.0 (link check)"})
    answer.raise_for_status()
    return answer.content


def main() -> int:
    sources = json.loads(SOURCES.read_text(encoding="utf-8"))
    changed = missing(sources, _get)
    for source, why in changed:
        print(f"LOOK  {source['for']}\n      {source['url']}\n      「{source['says']}」: {why}")
    print(f"{len(sources) - len(changed)} of {len(sources)} still say what was read.")
    return 1 if changed else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
