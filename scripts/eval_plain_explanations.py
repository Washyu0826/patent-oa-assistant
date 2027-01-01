"""Measure the explanations: on fictitious TIPO notices, and on the wording of real ones.

Four groups: ``cases``, the 74 short notices in data/cases; ``long``, those written for the
comparison table (data/eval/comparison_notices.json), with several objections each;
``layouts``, more long ones, by other authors and laid out differently
(data/eval/layout_notices.json); and ``real``, 75 passages of real refusals from published
decisions (eval_real_wording.py).

What is measured (and nothing else):

* how many plain statements the model produced, how many the source check
  removed and why, and for how many of those a second answer passed;
* whether every statement that would be SHOWN really quotes the notice —
  re-checked here with a plain substring test, independent of the checker;
* how many objections, and claims of an objection, end up without a sentence and
  are handed back to the reader as "read this one yourself";
* on the long notices, whether the original beside a statement is what the examiner holds
  against that claim, by the answer key, and not what is held against its neighbour;
* how many statements still carry a patent term (_PATENT_TERMS);
* seconds per notice on the computer that gave the answers, second reading included.

It does NOT measure whether the explanations are good. That needs readers.

The model's answers are kept (``recorded_model``), so an interrupted run goes on where it
stopped and the scoring can be repeated without a model:

    LLM_MODEL_LOCAL=gemma4:12b-it-qat python scripts/eval_plain_explanations.py --ask --out data/eval
    python scripts/eval_plain_explanations.py

``--again <earlier result> --answers <new file>`` has the notices read once more and only
counts how many come out word for word the same.

``--notices data/eval/unseen_notices.json --answers <new file> --ask`` reads notices that
are not in the exam.
"""

from __future__ import annotations

import argparse
import json
import re
import statistics
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.recorded_model import RecordedModel  # noqa: E402  (first: it lets the settings load)

# isort: split

from backend.ai_engine import explain  # noqa: E402
from backend.shared.models import PlainIssue  # noqa: E402
from scripts import eval_reading, eval_real_wording  # noqa: E402

ANSWERS = ROOT / "data/eval/answers_gemma4-12b-it-qat.jsonl"
UNSEEN = ROOT / "data/eval/unseen_notices.json"
# What an applicant would have to look up. Counted, never removed.
_PATENT_TERMS = re.compile("引證|先行詞|進步性|新穎性|技術特徵|申請專利範圍|附屬項|獨立項|通常知識|據以實現")


def by_other_authors(path: Path) -> dict[str, dict]:
    """Notices with the key their authors gave them, in the form of ``notices``."""
    out = {}
    for n in json.loads(path.read_text(encoding="utf-8")):
        objections = [
            {
                "claims": o["claims"],
                "grounds": sorted(eval_real_wording.grounds_of(o["law"])),
                "reasons": {
                    claim: sorted({s for r in o["reasons"] if claim in r["claims"] for s in r["sentences"]})
                    for claim in o["claims"]
                },
            }
            for o in n["objections"]
        ]
        out[n["id"]] = {"group": "layouts", "text": n["text"], "claims": _claims_of(n), "objections": objections}
    return out


def notices() -> dict[str, dict]:
    """``{id: {"group", "text", "claims"}}``; ``claims``: those the answer key objects to.
    The long ones also have ``objections``: the claims of each, its ``grounds``, as ``reasons``
    the sentences against each claim, ``{claim: [sentence, …]}``, and where the key tells them
    apart, those that say why anybody would combine the documents."""
    out = {}
    for case in json.loads((ROOT / "data/cases/manifest.json").read_text(encoding="utf-8"))["cases"]:
        if str(case["patent_no"]).startswith("TW"):
            text = (ROOT / "data/cases" / case["case_id"] / "oa.txt").read_text(encoding="utf-8")
            out[case["case_id"]] = {"group": "cases", "text": text, "claims": sorted(case.get("affected_claims") or [])}
    for n in json.loads((ROOT / "data/eval/comparison_notices.json").read_text(encoding="utf-8")):
        objections = [
            {
                "claims": o["claims"],
                "grounds": [o["kind"]],
                "reasons": {
                    claim: sorted({c["sentence"] for c in o["cells"] if c["has"] and claim in c["claims"]})
                    for claim in o["claims"]
                },
                "combined_because": o["why"],
            }
            for o in n["objections"]
        ]
        out[n["id"]] = {"group": "long", "text": n["text"], "claims": _claims_of(n), "objections": objections}
    out |= by_other_authors(ROOT / "data/eval/layout_notices.json")
    for p in json.loads((ROOT / "data/eval/real_wording.json").read_text(encoding="utf-8")):
        out[p["id"]] = {"group": "real", "text": p["text"], "claims": _claims_of(p)}
    return out


def _claims_of(key: dict) -> list[int]:
    return sorted({c for o in key["objections"] for c in o["claims"]})


def _beside_the_reason(issue: PlainIssue, objection: str, notice: dict) -> bool | None:
    """The original shown shares a sentence with what the key holds against every claim the
    statement is about. None where the key has nothing to say (an unclear wording)."""
    for key in notice.get("objections", []):
        if any(s in objection for said in key["reasons"].values() for s in said):
            break
    else:
        return None
    both = key.get("combined_because", [])
    reasons = [[*key["reasons"][c], *both] for c in issue.claims if key["reasons"].get(c)]
    if not reasons:
        return None

    def share(a: str, b: str) -> bool:
        at, other = notice["text"].index(a), notice["text"].index(b)
        return at < other + len(b) and other < at + len(a)

    return all(any(share(issue.quote, sentence) for sentence in sentences) for sentences in reasons)


def read(model: RecordedModel, notice_id: str, notice: dict) -> dict:
    """One notice the way the product reads it, without the comparison table."""
    text, before, broke_off = notice["text"], model.seconds, model.broke_off
    work = explain.Explainer(text, "confidential", tables=False)
    for ask in work.questions():
        ask()
    result, meta = work.so_far()
    claims_match = sorted(result.challenged_claims) == notice["claims"]
    if claims_match and "objections" in notice:
        claims_match = eval_reading.as_the_key(result.objections, notice["objections"])
    silent = result.unanswered or (result.issues and not result.read_twice)
    if silent and model.broke_off == broke_off:
        raise SystemExit(f"{notice_id}: the model was not available ({meta['model_used']})")
    return {
        "case_id": notice_id,
        "group": notice["group"],
        "seconds": round(model.seconds - before, 1),
        "objections_in_notice": len(result.objections),
        "shown": len(result.issues),
        "removed": [r.model_dump() for r in result.removed],
        "uncovered": len(result.uncovered),
        "claims_without_a_sentence": sum(
            len(u.claims or result.objections[u.objection].claims) for u in result.uncovered
        ),
        # Independent of the checker: a bare substring test.
        "shown_quotes_verbatim": sum(i.quote in text for i in result.issues),
        "claims_match_the_key": claims_match,
        # The page counts the claims and says so when the sum does not come out.
        "claims_pointed_out": bool(result.unread_claims) or not result.total_claims or not result.objections,
        "quote_is_the_reason": [_beside_the_reason(i, result.objections[i.objection].text, notice) for i in result.issues],
        "challenged": result.challenged_claims,
        "issues": [i.model_dump() for i in result.issues],
    }


def summarise(rows: list[dict], exam: dict[str, dict]) -> dict:
    shown, removed = sum(r["shown"] for r in rows), [x for r in rows for x in r["removed"]]
    seconds = [r["seconds"] for r in rows]
    # Passages are quotes: they do not say how many claims there are.
    whole = [r for r in rows if r["group"] != "real"]
    wrongly = [r["challenged"] != exam[r["case_id"]]["claims"] for r in whole]
    return {
        "notices": len(rows),
        "characters_median": statistics.median(len(exam[r["case_id"]]["text"]) for r in rows),
        "objections_in_notices": sum(r["objections_in_notice"] for r in rows),
        "statements_from_model": shown + len(removed),
        "statements_shown": shown,
        "statements_removed": len(removed),
        "removed_by_reason": dict(Counter(x["reason"] for x in removed)),
        "removed_and_replaced_by_a_second_answer": sum(x["replaced"] for x in removed),
        "shown_statements_with_verbatim_quote": sum(r["shown_quotes_verbatim"] for r in rows),
        "objections_left_for_the_reader": sum(r["uncovered"] for r in rows),
        "claims_objected_to": sum(len(r["challenged"]) for r in rows),
        "claims_without_a_sentence": sum(r["claims_without_a_sentence"] for r in rows),
        "statements_the_key_knows_the_reason_for": sum(b is not None for r in rows for b in r["quote_is_the_reason"]),
        "statements_beside_something_else": sum(b is False for r in rows for b in r["quote_is_the_reason"]),
        "statements_with_patent_terms": sum(bool(_PATENT_TERMS.search(i["plain"])) for r in rows for i in r["issues"]),
        "notices_whose_claims_match_the_answer_key": sum(r["claims_match_the_key"] for r in rows),
        "whole_notices": len(whole),
        "claims_read_wrongly_without_a_word": sum(w and not r["claims_pointed_out"] for w, r in zip(wrongly, whole, strict=True)),
        "claims_read_rightly_but_pointed_out": sum(r["claims_pointed_out"] and not w for w, r in zip(wrongly, whole, strict=True)),
        "seconds_median": round(statistics.median(seconds), 1),
        "seconds_max": round(max(seconds), 1),
    }


def compare_with(earlier: Path, rows: list[dict]) -> dict:
    def words(row: dict) -> list:
        return [(i["claims"], i["plain"], i["quote"], i["law"]) for i in row["issues"]]

    before = {c["case_id"]: words(c) for c in json.loads(earlier.read_text(encoding="utf-8"))["cases"]}
    both = [r for r in rows if r["case_id"] in before]
    other = [r["case_id"] for r in both if words(r) != before[r["case_id"]]]
    return {
        "compared_with": earlier.name,
        "notices": len(both),
        "word_for_word_the_same": len(both) - len(other),
        "different": other,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--answers", type=Path, default=ANSWERS)
    ap.add_argument("--ask", action="store_true", help="ask the model for the answers that are missing")
    ap.add_argument("--notices", type=Path, help="another file in the form of data/eval/layout_notices.json")
    ap.add_argument("--limit", type=int, help="first N notices only")
    ap.add_argument("--out", type=Path, help="folder for the result with every sentence")
    ap.add_argument("--again", type=Path, help="an earlier result to compare with, word for word")
    args = ap.parse_args()

    rows, exam = [], by_other_authors(args.notices) if args.notices else notices()
    with RecordedModel(args.answers, ask=args.ask) as model:
        for n, (notice_id, notice) in enumerate(list(exam.items())[: args.limit], 1):
            rows.append(read(model, notice_id, notice))
            r = rows[-1]
            line = f"[{n}] {notice_id} {r['seconds']:5.1f}s shown={r['shown']} removed={len(r['removed'])} uncovered={r['uncovered']}"
            print(line, file=sys.stderr, flush=True)
    result = {"measured_at": datetime.now().astimezone().isoformat(timespec="seconds"), **model.made_with}
    if args.again:
        result |= compare_with(args.again, rows)
    else:
        groups = {g: [r for r in rows if r["group"] == g] for g in ("cases", "long", "layouts", "real")}
        result |= {g: summarise(picked, exam) for g, picked in groups.items() if picked}
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if args.out:
        name = "same_notice_twice" if args.again else f"plain_explanations_{model.made_with['model'].replace(':', '-')}"
        args.out.mkdir(parents=True, exist_ok=True)
        kept = result if args.again else {"summary": result, "cases": rows}
        text = json.dumps(kept, ensure_ascii=False, indent=2) + "\n"
        (args.out / f"{name}.json").write_text(text, encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
