"""How right is the comparison table? Every cell against an answer key.

The notices and their keys (data/eval/comparison_notices.json) are fictitious and were
written by somebody who had not seen the rules or the prompt. A cell of a key is one thing
the examiner says: this document has this feature, or lacks it, or nobody needs a document
for it (document 0).

Three ways to fill the table are scored on the same notices:

* ``rules``    whatever stands beside a verb is taken for a feature; no model;
* ``model``    what the model answers, before anything is checked;
* ``product``  what a reader sees: the model's cells that passed the check.

A shown cell is right if the key has it: same document, same 「有」 or 「沒有」, same sentence,
same feature. ``opposite`` is the worst mistake, 「有」 for 「沒有」 or the other way round. A
difference the examiner concedes counts as shown in a row, or else as quoted to the reader
below the table. Where the rules cannot tell 「有」 from 「沒有」, the page gives the sentence
without a verdict: such a cell is neither right nor wrong, and is counted by itself. If they
read a concession in that sentence as the model does, the cell says so (「有差別」), and the key
says whether it is that feature.

Two more numbers need no model. ``read`` is what rules read and the page states as facts:
the objections, their claims and reasons, the documents put together. ``check`` is the check
by itself, with the key in the model's place: how many right cells it lets through, how many
it stops once they are made wrong (the opposite, another document, another feature), and how
many concessions the reader still gets if the model names none.

It does NOT measure whether the examiner is right, nor whether real notices are written
like these. The intervals take the cells for independent, which those of one notice are not:
with eight notices the true uncertainty is larger.

The model is asked once and its answers are kept (``recorded_model``). Scoring needs no model:

    LLM_MODEL_LOCAL=gemma4:12b-it-qat python scripts/eval_comparison.py --ask --out data/eval
    python scripts/eval_comparison.py
    python scripts/eval_comparison.py --rules-only
"""

from __future__ import annotations

import argparse
import json
import math
import statistics
import sys
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.recorded_model import RecordedModel  # noqa: E402  (first: it lets the settings load)

# isort: split

from backend.ai_engine import compare, injection_guard, notice_text, oa_analyzer  # noqa: E402
from backend.ai_engine.notice_text import fold  # noqa: E402

NOTICES = ROOT / "data/eval/comparison_notices.json"
ANSWERS = ROOT / "data/eval/answers_gemma4-12b-it-qat.jsonl"


@dataclass(frozen=True)
class Cell:
    """One thing said about one feature: by the key, by a model or on the page."""

    feature: str
    document: int
    has: bool | None  # None: the page gives the sentence and does not say which
    sentence: str
    where: str | None = None
    wording: str = ""  # key only: the longest stretch that is still about this feature


def _same_sentence(a: str, b: str) -> bool:
    a, b = (fold(s).strip("。；;") for s in (a, b))
    return bool(a and b) and (a in b or b in a)


def _same_feature(shown: Cell, key: Cell) -> bool:
    """The shown words name the key's feature, or are part of its longer wording."""
    words = fold(shown.feature)
    return len(words) >= 2 and (fold(key.feature) in words or words in fold(key.wording))


def _about_the_same(shown: Cell, key: Cell) -> bool:
    """Whatever it says of it: ``has`` is not looked at."""
    return shown.document == key.document and _same_feature(shown, key) and _same_sentence(shown.sentence, key.sentence)


def _share(part: int, whole: int) -> dict:
    """A share with its 95% interval (Wilson)."""
    if not whole:
        return {"n": 0, "of": 0}
    p, z = part / whole, 1.96
    middle = (p + z * z / (2 * whole)) / (1 + z * z / whole)
    half = z * math.sqrt(p * (1 - p) / whole + z * z / (4 * whole * whole)) / (1 + z * z / whole)
    return {
        "n": part,
        "of": whole,
        "percent": round(100 * p, 1),
        "interval_95": [round(100 * (middle - half), 1), round(100 * (middle + half), 1)],
    }


def _is_conceded(cell: Cell) -> bool:
    return not cell.has or cell.document == 0


def score(shown: list[Cell], key: list[Cell], quoted: list[Cell], pointed: list[Cell] = ()) -> dict:
    """One notice, one way of filling the table. ``pointed``: the cells that give a sentence and
    no verdict. One with ``has`` is a cell in whose sentence the rules read a concession as well."""
    both = [p for p in pointed if p.has is not None]
    found = {k for k in key if any(_about_the_same(s, k) and s.has == k.has for s in shown)}
    wrong = []
    for s in shown:
        same = [k for k in key if _about_the_same(s, k)]
        if any(k.has == s.has for k in same):
            continue
        wrong.append({"why": "opposite" if same else "not_in_key", **_plain(s)})
    handed = {
        k
        for k in key
        if _is_conceded(k)
        and k not in found
        and any(u.document == k.document and _same_sentence(u.sentence, k.sentence) for u in [*quoted, *both])
    }
    somewhere = found | handed
    unsure = {k for k in key if k not in somewhere and any(_about_the_same(p, k) for p in pointed)}
    places = []
    for k in found:
        if k.has and k.document:
            given = [s.where for s in shown if s.has == k.has and _about_the_same(s, k)]
            places.append({"feature": k.feature, "key": k.where, "shown": given, "is": _place(k.where, given)})
    return {
        "shown": len(shown),
        "right": len(shown) - len(wrong),
        "wrong": wrong,
        "key": len(key),
        "found": len(found),
        "pointed": len(pointed),
        "pointed_at_the_right_sentence": sum(any(_about_the_same(p, k) for k in key) for p in pointed),
        "given_without_a_verdict": len(unsure),
        "read_as_a_concession_by_both": len(both),
        "of_these_about_that_feature": sum(any(_about_the_same(p, k) and p.has == k.has for k in key) for p in both),
        "missed": [_plain(k) for k in key if k not in somewhere and k not in unsure],
        "conceded": sum(map(_is_conceded, key)),
        "conceded_in_a_row": sum(map(_is_conceded, found)),
        "conceded_quoted": len(handed),
        "places": places,
    }


def _place(key: str | None, given: list[str | None]) -> str:
    named = [fold(g) for g in given if g]
    if not named:
        return "left_open" if key else "right"
    return "right" if key and any(g in fold(key) or fold(key) in g for g in named) else "wrong"


def _plain(cell: Cell) -> dict:
    return {k: v for k, v in vars(cell).items() if k in ("feature", "document", "has", "sentence")}


def total(rows: list[dict]) -> dict:
    def add(name: str) -> int:
        return sum(r[name] if isinstance(r[name], int) else len(r[name]) for r in rows)

    places = [p["is"] for r in rows for p in r["places"]]
    rows_or_quoted = add("conceded_in_a_row") + add("conceded_quoted")
    return {
        "shown_cells_that_are_right": _share(add("right"), add("shown")),
        "opposite_cells": sum(w["why"] == "opposite" for r in rows for w in r["wrong"]),
        "cells_of_the_key_shown": _share(add("found"), add("key")),
        "cells_of_the_key_without_a_verdict": _share(add("given_without_a_verdict"), add("key")),
        "cells_of_the_key_nowhere_on_the_page": _share(add("missed"), add("key")),
        "sentences_without_a_verdict_that_speak_of_it": _share(add("pointed_at_the_right_sentence"), add("pointed")),
        "read_as_a_concession_by_both_and_of_that_feature": _share(
            add("of_these_about_that_feature"), add("read_as_a_concession_by_both")
        ),
        "concessions_in_a_row": _share(add("conceded_in_a_row"), add("conceded")),
        "concessions_in_a_row_or_quoted": _share(rows_or_quoted, add("conceded")),
        "places": {kind: places.count(kind) for kind in ("right", "left_open", "wrong")},
    }


# ---------------------------------------------------------------------------
# The three ways
# ---------------------------------------------------------------------------


def _shown(tables: list) -> tuple[list[Cell], list[Cell], list[Cell]]:
    rows = [Cell(r.feature, c.document, c.has, c.quote, c.where) for t in tables for r in t.rows for c in r.said]
    unsure = [
        Cell(r.feature, c.document, c.document == 0 if c.conceded else None, c.quote)
        for t in tables
        for r in t.rows
        for c in r.to_read
    ]
    return rows, [Cell("", c.document, c.has, c.quote) for t in tables for c in t.unlisted], unsure


def _unchecked(point: compare.Point, rows: list) -> list[Cell]:
    """The model's cells as it wrote them."""
    out = []
    for row in rows:
        said = row.get("said") if isinstance(row, dict) else None
        for cell in said if isinstance(said, list) else []:
            try:
                n, document, has = int(cell["sentence"]) - 1, int(cell["document"]), bool(cell["has"])
            except (KeyError, TypeError, ValueError):
                continue
            sentence = point.lines[n] if 0 <= n < len(point.lines) else ""
            out.append(Cell(str(row.get("feature") or ""), document, has or document == 0, sentence))
    return out


def _passes(point: compare.Point, n: int, feature: str, document: int, has: bool) -> bool:
    cell = {"sentence": n + 1, "document": document, "has": has}
    return any(row.said for row in point.table([{"feature": feature, "said": [cell]}], asked=True).rows)


def check_alone(points: list[compare.Point], notice: dict) -> dict:
    """The key in the model's place: right cells, and cells the key never says."""
    right, wrong = [], []
    for o in notice["objections"]:
        said = {(c["feature"], c["document"], c["has"]) for c in o["cells"]}
        documents = {0} | {c["document"] for c in o["cells"]}
        tried = set()
        for c in o["cells"]:
            feature, document, has = c["feature"], c["document"], c["has"]
            lines = ((p, n) for p in points for n, line in enumerate(p.lines) if _same_sentence(line, c["sentence"]))
            # Not the 「請求項 5、6：」 it starts with, which is a line of its own.
            point, n = max(lines, key=lambda at: len(at[0].lines[at[1]]), default=(None, 0))
            cell = {"feature": feature, "document": document, "has": has, "sentence": c["sentence"]}
            right.append({**cell, "passed": point is not None and _passes(point, n, feature, document, has)})
            if point is None:
                continue
            made = [("opposite", feature, document, not has)] if document else []
            made += [("another_document", feature, d, has or d == 0) for d in sorted(documents - {document})]
            made += [("another_feature", f, document, has) for f in sorted({f for f, _d, _h in said} - {feature})]
            for kind, *changed in made:
                if tuple(changed) not in said and (n, *changed) not in tried:
                    tried.add((n, *changed))
                    f, d, h = changed
                    cell = {"feature": f, "document": d, "has": h, "sentence": c["sentence"]}
                    wrong.append({"kind": kind, **cell, "passed": _passes(point, n, f, d, h)})
    _rows, quoted, _unsure = _shown([p.table([], asked=True) for p in points])
    left = score([], _key(notice), quoted)
    return {"right": right, "wrong": wrong, "conceded": left["conceded"], "read_by_rules": left["conceded_quoted"]}


def total_check(rows: list[dict]) -> dict:
    right = [c["passed"] for r in rows for c in r["right"]]
    wrong = [(c["kind"], not c["passed"]) for r in rows for c in r["wrong"]]
    return {
        "right_cells_let_through": _share(sum(right), len(right)),
        "wrong_cells_stopped": {
            kind: _share(sum(ok for k, ok in wrong if k == kind), sum(k == kind for k, _ok in wrong))
            for kind in ("opposite", "another_document", "another_feature")
        },
        "concessions_read_without_a_model": _share(sum(r["read_by_rules"] for r in rows), sum(r["conceded"] for r in rows)),
    }


def _rows(notice: str, point: compare.Point) -> list:
    """What the model says about one point, before anything is checked."""
    try:
        reply = oa_analyzer._guarded_chat(
            system=compare._SYSTEM, user=point.request(), intent="compare_claims", security_level="confidential"
        )
    except injection_guard.InjectionDetected:
        sys.exit(f"{notice}: the answer was taken for an injection; look at it before scoring")
    rows = oa_analyzer._safe_json(reply.text).get("rows")
    return rows if isinstance(rows, list) else []


def _key(notice: dict) -> list[Cell]:
    return [
        Cell(c["feature"], c["document"], c["has"], c["sentence"], c["where"], c["wording"])
        for o in notice["objections"]
        for c in o["cells"]
    ]


def read_by_rules(notice: dict, objections: list) -> dict:
    """What the page states as facts, no model involved: which objections there are, to
    which claims, for what reason, and which documents are put together and why."""
    out, met = [], []
    for o in notice["objections"]:
        read = next((x for x in objections if fold(o["starts_with"]) in fold(x.text)), None)
        met.append(read)
        documents, why, gap = compare.combination(read) if read else ([], [], None)
        kind = next((g for g in read.grounds if g in ("novelty", "inventive_step")), "other") if read else None
        out.append(
            {
                "objection": o["starts_with"],
                "found": read is not None,
                "claims_right": bool(read) and sorted(read.claims) == sorted(o["claims"]),
                "claims_read": sorted(read.claims) if read else [],
                "claims_in_key": sorted(o["claims"]),
                "kind_right": kind == o["kind"],
                "documents_right": documents == sorted(o["combined"]),
                "documents_read": documents,
                "documents_in_key": o["combined"],
                "reasons_in_key": len(o["why"]),
                "reasons_found": sum(any(_same_sentence(w, k) for w in why) for k in o["why"]),
                "gap": gap,
            }
        )
    extra = [{"claims": sorted(x.claims), "text": x.text[:120]} for x in objections if not any(x is m for m in met)]
    return {"objections": out, "extra": extra}


def total_read(rows: list[dict]) -> dict:
    every = [o for r in rows for o in r["objections"]]
    return {
        "objections_found": _share(sum(o["found"] for o in every), len(every)),
        "objections_made_up": sum(len(r["extra"]) for r in rows),
        "claims_right": _share(sum(o["claims_right"] for o in every), len(every)),
        "kind_right": _share(sum(o["kind_right"] for o in every), len(every)),
        "documents_put_together_right": _share(sum(o["documents_right"] for o in every), len(every)),
        "reasons_to_combine_found": _share(sum(o["reasons_found"] for o in every), sum(o["reasons_in_key"] for o in every)),
    }


def examine(notices: list[dict], model: RecordedModel | None) -> dict:
    """``model=None``: the rules only."""
    ways: dict[str, list[dict]] = {"rules": []} if model is None else {"rules": [], "model": [], "product": []}
    out, seconds = [], []
    for notice in notices:
        objections = notice_text.objections_in(notice["text"])
        points = compare.points(objections, notice_text.NoticeIndex(notice["text"]))
        key = _key(notice)
        tables = {"rules": [p.table(p.by_rules(), asked=True) for p in points]}
        result = {
            "id": notice["id"],
            "characters": len(notice["text"]),
            "read": read_by_rules(notice, objections),
            "check": check_alone(points, notice),
        }
        if model is not None:
            before = model.seconds
            rows = [_rows(notice["id"], p) for p in points]
            seconds.append(model.seconds - before)
            tables["product"] = [p.table(r, asked=True) for p, r in zip(points, rows, strict=True)]
            result["model"] = score([c for p, r in zip(points, rows, strict=True) for c in _unchecked(p, r)], key, [])
            result["refused"] = sum(t.refused for t in tables["product"])
            print(f"{notice['id']}: {seconds[-1]:.1f} s", file=sys.stderr, flush=True)
        for way, made in tables.items():
            result[way] = score((shown := _shown(made))[0], key, *shown[1:])
        for way in ways:
            ways[way].append(result[way])
        out.append(result)
    summary = {
        "notices": len(out),
        "read": total_read([n["read"] for n in out]),
        "check": total_check([n["check"] for n in out]),
        **{way: total(rows) for way, rows in ways.items()},
        **({"seconds_per_notice_median": round(statistics.median(seconds), 1)} if seconds else {}),
    }
    return {"summary": summary, "notices": out}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--notices", type=Path, default=NOTICES)
    ap.add_argument("--answers", type=Path, default=ANSWERS)
    ap.add_argument("--ask", action="store_true", help="ask the model for the answers that are missing")
    ap.add_argument("--rules-only", action="store_true", help="without a model")
    ap.add_argument("--out", type=Path, help="folder for the result with every cell")
    args = ap.parse_args()

    notices = json.loads(args.notices.read_text(encoding="utf-8"))
    made_with = {}
    if args.rules_only:
        result = examine(notices, None)
    else:
        with RecordedModel(args.answers, ask=args.ask) as model:
            result = examine(notices, model)
        made_with = model.made_with
    measured_at = datetime.now().astimezone().isoformat(timespec="seconds")
    result["summary"] = {"measured_at": measured_at, **made_with, **result["summary"]}
    print(json.dumps(result["summary"], ensure_ascii=False, indent=1))
    if args.out:
        path = args.out / ("comparison_rules.json" if args.rules_only else "comparison.json")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
        print(f"written: {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
