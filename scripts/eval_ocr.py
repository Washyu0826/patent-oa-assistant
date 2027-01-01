"""How well is a notice read from paper on this computer?

    python scripts/eval_ocr.py                             the recogniser the product would use here
    python scripts/eval_ocr.py --try "--psm 3" "--psm 6"   Tesseract: compare its own switches
    python scripts/eval_ocr.py --show                      and print what was read

Three pictures of one fictitious notice set in 標楷體, as the office's are
(tests/data/letter_pictures): a scan, a photo by a phone, slightly turned and unevenly lit, and
one taken in a dim room. Counted are the characters that come out right, and whether the rules
read the same facts from the picture as from the text.

Limits: one notice, and the pictures are drawn, not taken. Folds, stamps and real shadows are
harder.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import unicodedata
from difflib import SequenceMatcher
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("LLM_MODE", "mock")
os.environ.setdefault("JWT_SECRET", "only-to-load-the-settings-nobody-signs-in-here")

from backend import reader  # noqa: E402
from backend.ai_engine import notice_text, ocr_letter, tw_notice  # noqa: E402
from backend.ai_engine.oa_analyzer import extract_received_date  # noqa: E402

PICTURES = ROOT / "tests/data/letter_pictures"


def facts(text: str) -> dict:
    issued, period = extract_received_date(text, labelled_only=True), tw_notice.printed_period(text)
    return {
        "issued": issued.date().isoformat() if issued else None,
        "period": [period.months, period.days] if period else None,
        "claims": notice_text.total_claims(text),
        "objections": [[sorted(o.claims), sorted(o.grounds)] for o in notice_text.objections_in(text)],
    }


def _bare(text: str) -> str:
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", text))


def read(picture: Path, key: str) -> dict:
    kind = "image/png" if picture.suffix == ".png" else "image/jpeg"
    gray = reader.open_file(picture.read_bytes(), kind).pages[0].gray()
    began = time.monotonic()
    texts, engine = ocr_letter.read_pages([gray])
    seconds = round(time.monotonic() - began, 1)
    want, got, right, said = _bare(key), _bare(texts[0]), facts(key), facts(texts[0])
    same = sum(b.size for b in SequenceMatcher(None, want, got, autojunk=False).get_matching_blocks())
    return {
        "picture": picture.name,
        "engine": engine,
        "characters_right": round(same / len(want), 3),
        "characters_too_many": len(got) - same,
        "facts_wrong": {name: said[name] for name in right if said[name] != right[name]},
        "seconds": seconds,
        "text": texts[0],
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--try", dest="switches", nargs="+", default=[" ".join(ocr_letter.TESSERACT_SWITCHES)], metavar="SWITCHES")
    ap.add_argument("--show", action="store_true")
    ap.add_argument("--out", help="also write the results to this JSON file")
    args = ap.parse_args()
    key, rows = (PICTURES / "notice.txt").read_text(encoding="utf-8"), []
    for switches in args.switches:
        ocr_letter.TESSERACT_SWITCHES = tuple(switches.split())
        for picture in sorted(p for p in PICTURES.iterdir() if p.suffix != ".txt"):
            row = {"switches": switches, **read(picture, key)}
            rows.append(row)
            wrong = "  ".join(f"{k}: {json.dumps(v, ensure_ascii=False)}" for k, v in row["facts_wrong"].items()) or "facts right"
            print(
                f"{switches or '-':12} {row['picture']:13} {row['characters_right']:6.1%} right, "
                f"{row['characters_too_many']:3} too many, {row['seconds']:4} s  {wrong}"
            )
            if args.show:
                print(row["text"], "\n" + "-" * 60)
    if args.out:
        Path(args.out).write_text(json.dumps(rows, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
