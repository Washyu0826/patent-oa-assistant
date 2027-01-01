"""How well do the rules read a notice that states several objections? No model.

Everything the page says without a model, and every question the model is asked, rests on
this reading: which claims stand under which reason, and which sentences are about which
claim. Counted against an answer key:

* objections  the claims of each reason, exactly as in the key;
* claims      what the model is given about a claim holds the reason the examiner has against
              that claim, and no sentence that is only about another one. A model that gets the
              reasons of two claims explains one with the reason of the other;
* pointers    whichever sentence of its part the model points at, the original shown beside its
              explanation is one that the key has as the reason.

    python scripts/eval_reading.py [--errors] [--group layouts]
    python scripts/eval_reading.py --notices data/eval/unseen_notices.json

The second line reads notices that are not in the exam. Count them before anybody looks at an
error, and write the count down: that first count is the only one that says how the rules do on
notices they have not seen (docs/evaluation/unseen_notices_2027-01-01.json). The ones kept there
have been looked at since; for another first count somebody else has to write new ones.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.ai_engine import notice_text, source_check  # noqa: E402
from backend.ai_engine.notice_text import ObjectionText, Part, Span  # noqa: E402

# The words of 26(2) decide which of its two reasons it is, and two readers may differ on that.
KINDS = ({"novelty"}, {"inventive_step"}, {"new_matter"}, {"unity"}, {"clarity", "support", "other"})


def claims_by_kind(objections: list[tuple[set[int] | frozenset[int], list[str]]]) -> list[set[int]]:
    return [set().union(*(claims for claims, grounds in objections if kinds & set(grounds))) for kinds in KINDS]


def as_the_key(read: list[ObjectionText], key: list[dict]) -> bool:
    return claims_by_kind([(o.claims, list(o.grounds)) for o in read]) == claims_by_kind(
        [(set(o["claims"]), o["grounds"]) for o in key]
    )


def _touches(text: str, span: Span, sentence: str) -> bool:
    at = text.find(sentence)
    return at >= 0 and span[0] < at + len(sentence) and at < span[1]


def _parts_with(notice: dict, read: list[ObjectionText], claim: int, objection: dict) -> list[Part]:
    """What the model is asked with about this claim, where it holds the claim's reason."""
    here = (p for o in read if set(objection["claims"]) & o.claims for p in o.parts if claim in p.claims)
    return [p for p in here if any(_touches(notice["text"], p.span, s) for s in objection["reasons"][claim])]


def _of_others(notice: dict, part: Part, claim: int, objection: dict) -> list[str]:
    """Sentences of the part that the key has only against claims it is not about."""
    about = {claim, *part.claims}
    own = {s for c in about for s in objection["reasons"].get(c, ())}
    others = {s for o in notice["objections"] for c, said in o["reasons"].items() if c not in about for s in said}
    return [s for s in others - own if _touches(notice["text"], part.span, s)]


def _shown_beside(text: str, part: Part, claim: int) -> list[Span]:
    """The original for each sentence of the part a model may point at; not the ones for which
    its explanation is refused, as about another claim or about nothing that is wrong."""
    out = []
    for at in notice_text.sentences(text, part.span):
        span = source_check._whole_sentence(text, *at, part)
        about = notice_text.claims_about(text[slice(*span)]) | notice_text.found_wrong(text[slice(*span)])
        if part.claims and (about & part.claims and claim not in about or about & part.others and not about & part.claims):
            continue
        shown = source_check._with_reason(text, span, part)
        if not notice_text.only_clears(text[slice(*shown)]) and not source_check._is_the_applicants(text, shown, part):
            out.append(shown)
    return out


def read(notice: dict) -> dict:
    text, objections = notice["text"], notice_text.objections_in(notice["text"])
    out = {"id": notice["id"], "as_the_key": as_the_key(objections, notice["objections"])}
    out |= {"claims": 0, "claims_right": 0, "pointers": 0, "pointers_right": 0, "errors": []}
    if not out["as_the_key"]:
        out["errors"].append(f"read {[(sorted(o.claims), o.grounds) for o in objections]}")
    for objection in notice["objections"]:
        for claim, reason in objection["reasons"].items():
            if not reason:
                continue
            out["claims"] += 1
            parts = _parts_with(notice, objections, claim, objection)
            if not parts:
                out["errors"].append(f"claim {claim}: its reason is in no part")
                continue
            part = min(parts, key=lambda p: p.span[1] - p.span[0])
            if mixed := _of_others(notice, part, claim, objection):
                out["errors"].append(f"claim {claim}: together with {len(mixed)} sentences about others")
            else:
                out["claims_right"] += 1
            for shown in _shown_beside(text, part, claim):
                right = any(_touches(text, shown, s) for s in [*reason, *objection.get("combined_because", [])])
                out["pointers"] += 1
                out["pointers_right"] += right
                if not right:
                    out["errors"].append(f"claim {claim}: beside 「{text[slice(*shown)][:60]}」")
    return out


def examine(notices: list[dict]) -> dict:
    rows = [read(n) for n in notices]
    total = {k: sum(r[k] for r in rows) for k in ("claims", "claims_right", "pointers", "pointers_right")}
    return {"summary": {"notices": len(rows), "as_the_key": sum(r["as_the_key"] for r in rows), **total}, "notices": rows}


def notices(group: str | None = None) -> list[dict]:
    """Those with several objections and a key that names the sentences against each claim."""
    from scripts.eval_plain_explanations import notices as every

    return [{"id": i, **n} for i, n in every().items() if "objections" in n and group in (None, n["group"])]


def unseen(path: Path) -> list[dict]:
    from scripts.eval_plain_explanations import by_other_authors

    return [{"id": i, **n} for i, n in by_other_authors(path).items()]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--errors", action="store_true")
    ap.add_argument("--group", choices=("long", "layouts"))
    ap.add_argument("--notices", type=Path, help="another file in the form of data/eval/layout_notices.json")
    args = ap.parse_args()
    result = examine(unseen(args.notices) if args.notices else notices(args.group))
    print(json.dumps(result["summary"], ensure_ascii=False))
    for row in result["notices"] if args.errors else []:
        for error in row["errors"]:
            print(row["id"], error.replace("\n", "/"))
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
