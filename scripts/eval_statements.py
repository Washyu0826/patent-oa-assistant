"""Do the rules read a sentence of the examiner the right way round?

The model says of every feature whether a cited document has it, and rules hold each answer
against the sentence (backend/ai_engine/statements.py). Read the wrong way round, a sentence
would confirm a wrong answer: 「有」 to an applicant whose best argument is that the document has
it not. So what counts here is not how many sentences the rules can read but how many they
read as their opposite. Where they are silent the page gives the sentence and no verdict.

    python scripts/eval_statements.py            the counts; no model needed
    python scripts/eval_statements.py --errors   and the sentences that are not read as the key says
    python scripts/eval_statements.py --unseen   the last 80 pieces instead

The 679 pieces are data/eval/examiner_sentences.json; who wrote them and what they do not show
stands at its top. The rules have been corrected with them, so this is a test that they do not
forget. --unseen reads data/eval/unseen_sentences.json, which is no part of the exam: concessions
without any word of denial (不, 未, 無 …), the kind the rules know least about. One of them has led
to a repair (h079). What the rules did with each batch at first sight is in docs/evaluation/README.md.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.ai_engine import notice_text, statements  # noqa: E402

SENTENCES = ROOT / "data/eval/examiner_sentences.json"
UNSEEN = ROOT / "data/eval/unseen_sentences.json"


def read(text: str, feature: str, document: int) -> bool | None:
    """What the rules make of it, as the comparison table asks them: None unless every sentence
    that speaks about the document says the same."""
    spans = notice_text.sentences(text, (0, len(text)))
    passage = statements.Passage([notice_text.flat(text[slice(*s)]) for s in spans])
    said = {
        passage.said(notice_text.flat(feature), n, window)
        for n in range(len(passage.lines))
        for window in passage.windows(n, document)
    } - {None}
    return said.pop() if len(said) == 1 else None


def examine(sentences: list[dict]) -> dict:
    """``summary``: for what the key says, how the rules read it. ``errors``: every cell that is
    not read as the key has it."""
    summary = {says: {"cells": 0, "has": 0, "lacks": 0, "silent": 0} for says in ("has", "lacks", "neither")}
    errors = []
    for entry in sentences:
        for cell in entry["cells"]:
            got = read(entry["text"], cell["feature"], cell["document"])
            how = {True: "has", False: "lacks", None: "silent"}[got]
            summary[cell["says"]]["cells"] += 1
            summary[cell["says"]][how] += 1
            if how != {"neither": "silent"}.get(cell["says"], cell["says"]):
                errors.append({"id": entry["id"], **cell, "read": how, "text": entry["text"]})
    wrong = sum(summary[says][how] for says, how in (("has", "lacks"), ("lacks", "has"), ("neither", "has"), ("neither", "lacks")))
    summary["read_the_wrong_way_round"] = {"n": wrong, "of": sum(summary[says]["cells"] for says in ("has", "lacks", "neither"))}
    summary["left_to_the_reader"] = {
        "n": summary["has"]["silent"] + summary["lacks"]["silent"],
        "of": summary["has"]["cells"] + summary["lacks"]["cells"],
    }
    return {"summary": summary, "errors": errors}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--errors", action="store_true", help="print the sentences that are not read as the key says")
    ap.add_argument("--unseen", action="store_true", help="the last 80 pieces, which are no part of the exam")
    args = ap.parse_args()
    source = UNSEEN if args.unseen else SENTENCES
    result = examine(json.loads(source.read_text(encoding="utf-8"))["sentences"])
    print(json.dumps(result["summary"], indent=1))
    if args.errors:
        for e in result["errors"]:
            print(f"\n{e['id']}  引證 {e['document']}  {e['feature']}\n  key: {e['says']}  read: {e['read']}\n  {e['text']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
