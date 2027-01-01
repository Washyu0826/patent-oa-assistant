"""Do the rules read the way real examiners write?

The notices of the other exams were written by AI. These 75 passages were not: they are what
the patent office wrote, or what a court or the office itself reports it to have written, cut
from published judgments and case collections (data/eval/real_wording.json, each with its
address). Another AI, which had not seen the rules, wrote down which claims each passage
objects to, on what article and with which documents.

    python scripts/eval_real_wording.py            the counts; no model needed
    python scripts/eval_real_wording.py --errors   and what was read differently

Limits: pieces of a notice, not whole ones; older cases use the numbers the Act had then; the
key was written by one AI and checked by nobody else. The rules were corrected with these
passages, so this is a test that they do not forget. What they did the first time they saw
them is in docs/evaluation/README.md.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.ai_engine import notice_text  # noqa: E402

PASSAGES = ROOT / "data/eval/real_wording.json"
# The article a passage rests on, by what it asks for. Before 2013 the Act counted differently
# (22(4), 26(3), 49(4)); a design has articles of its own (122).
_ASKS = {
    "22-1": {"novelty"},
    "23": {"novelty"},
    "122-1": {"novelty"},
    "22-2": {"inventive_step"},
    "22-4": {"inventive_step"},
    "26-1": {"support"},
    "26-2": {"clarity", "support"},
    "26-3": {"clarity", "support"},
    "32-2": {"unity"},  # before 2013
    "33": {"unity"},
    "43-2": {"new_matter"},
    "49-4": {"new_matter"},
}


def _number(law: str) -> str:
    return "-".join(re.findall(r"\d+", law)[:2])


def grounds_of(law: str) -> set[str]:
    """What the page calls an objection under this article."""
    return _ASKS.get(_number(law), {"other"})


def _compare(read: set, key: set) -> str:
    return "right" if read == key else "nothing" if not read else "too_many" if read - key else "too_few"


def _reasons(read: set[str], laws: set[str]) -> str:
    asked = [_ASKS[law] for law in laws if law in _ASKS]
    if len(asked) < len(laws):  # an article the page has no name for
        read = read - {"other"}
        if not asked and not read:
            return "right"
    if not read:
        return "nothing"
    if read - set().union(*asked):
        return "too_many"
    return "right" if all(kinds & read for kinds in asked) else "too_few"


def read(passage: dict) -> dict:
    found, key = notice_text.objections_in(passage["text"]), passage["objections"]
    claims = set().union(*(o["claims"] for o in key))
    documents = set().union(*(o["documents"] for o in key))
    laws = {_number(law) for o in key for law in o["law"]}
    read_claims = set().union(*(o.claims for o in found))
    read_documents = set().union(*(notice_text.documents_in(o.text) for o in found))
    reasons = set().union(*(o.grounds for o in found))
    return {
        "id": passage["id"],
        "claims": _compare(read_claims, claims),
        "reasons": _reasons(reasons, laws),
        # A document that is named and not relied on is still named.
        "documents": "right" if documents <= read_documents else "nothing" if not read_documents else "too_few",
        "key": {"claims": sorted(claims), "laws": sorted(laws), "documents": sorted(documents)},
        "read": {"claims": sorted(read_claims), "reasons": sorted(reasons), "documents": sorted(read_documents)},
    }


def examine(passages: list[dict]) -> dict:
    rows = [read(p) for p in passages]
    counts = {what: dict(Counter(r[what] for r in rows)) for what in ("claims", "reasons", "documents")}
    return {"summary": {"passages": len(rows), **counts}, "passages": rows}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--errors", action="store_true")
    args = ap.parse_args()
    result = examine(json.loads(PASSAGES.read_text(encoding="utf-8")))
    print(json.dumps(result["summary"], ensure_ascii=False, indent=1))
    if args.errors:
        for row in result["passages"]:
            if {row["claims"], row["reasons"], row["documents"]} != {"right"}:
                print(json.dumps(row, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
