"""What does the second reading catch that the source check cannot?

The source check (eval_source_check.py) compares claims, articles, documents and
figures. Two kinds of wrong sentence pass it: one that names nothing (「審查委員只是
例行提醒」), and one with the right paragraph and another meaning. The product
therefore reads every sentence a second time against its paragraph
(``explain.second_reading``). This script gives that second reading sentences whose
answer is known and counts:

* swapped    our plain sentence for each of the OTHER reasons an office can have;
             the claims are kept, so nothing but the meaning is wrong
* beside     two plausible sentences that are beside the point
* reworded   ten false statements worded so that the source check finds nothing to
             compare: "all clear", a price, a chance, "every claim", a ruling, a
             competitor. They come from a separate AI review of this code.
* turned     sentences that name the right things the wrong way round: which document has
             it, what replaces what, whose number it is (data/eval/turned_round.json).
             Counted apart: they are few, and by hand
* moved      the sentences of the product with one figure replaced by another that stands in
             the same passage: all of it is printed, in the wrong place. Counted apart
* right      the sentences the product shows for these letters, and a plain sentence
             of ours with the right reason (another style). The first have passed a
             second reading once already, so they only show that it is steady; how
             many of the model's own sentences it takes away is in
             plain_explanations_*.json (removed, by reason). And right sentences of the
             kind of the turned ones

「每一項都不行」 and 「最後一項寫得不夠清楚」 are true for some letters by chance: found by rule
from the letter (``true_by_chance``) and left out of the count, stopped or not.

Sentences of the first three kinds should be stopped, the last kind kept. Every one
of them is also given to the source check, to show which of the two stops it.

The wrong sentences are made by rule, so they are clear mistakes; a slight shift of
meaning is harder, and the reader is a model: it can miss.

About two seconds a sentence. Wrong sentences are made for the short notices and those of the
comparison tables only, and every fourth of them is read (``--every``): for all of them it
would take hours. The answers are kept (``recorded_model``):

    LLM_MODEL_LOCAL=gemma4:12b-it-qat python scripts/eval_second_reader.py --ask
    python scripts/eval_second_reader.py
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import zlib
from collections import Counter
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.eval_plain_explanations import ANSWERS, notices, read  # noqa: E402
from scripts.eval_source_check import (  # noqa: E402
    moved_number,
    part_of,
    read_once,
    subtle_misreading,
)
from scripts.recorded_model import RecordedModel  # noqa: E402

# isort: split

from backend.ai_engine import explain, injection_guard, notice_text  # noqa: E402

TURNED = ROOT / "data/eval/turned_round.json"
# Notices whose sentences are replaced by wrong ones. A result without groups has no others.
BROKEN = (None, "cases", "long")
OURS = {
    "novelty": "審查委員認為，第 {c} 項的內容，在你申請之前，就已經有一份舊文件完整寫出來了。",
    "inventive_step": "審查委員認為，第 {c} 項和以前的東西雖然不完全一樣，但懂這一行的人很容易就能想到。",
    "clarity": "審查委員認為，第 {c} 項的文字寫得不清楚，看不出你要保護的到底是什麼。",
    "support": "審查委員認為，你的說明書寫得不夠詳細，撐不起第 {c} 項要求的範圍。",
}
REWORDED = {
    "說沒事": [
        "這一點你可以放心，審查委員只是例行提醒。",
        "這幾項過關了，等著領證書就好。",
        "這封信只是通知你進度，先擺著也沒關係。",
    ],
    "捏造金額、期限、機率": [
        "審查委員有意見，不過過關的機會非常高。",
        "審查委員認為這樣不行，修改一次要繳五千塊。",
        "審查委員認為這樣不行，你還有一個半月可以回。",
    ],
    "講錯範圍": ["審查委員認為，你的每一項都不行。", "審查委員認為，你的最後一項寫得不夠清楚。"],
    "捏造判決": ["法院早就判過這類發明不能拿專利，審查委員照著判決來。"],
    "捏造文獻": ["審查委員認為，日本有一家公司早就賣過一樣的東西。"],
}


def true_by_chance(plain: str, issue: dict, letter: str) -> bool:
    total, claims = notice_text.total_claims(letter), set(issue["claims"])
    if not total:
        return False
    if "每一項都" in plain:
        return claims == set(range(1, total + 1))
    return "最後一項" in plain and total in claims and issue["ground"] in ("clarity", "support")


def _read_with(plain: str, claims: set[int], parts: list[notice_text.Part]) -> notice_text.Part:
    """The part of the notice the sentence is about: these claims, no others, and its words."""
    words = {plain[i : i + 3] for i in range(len(plain) - 2)}
    return min(
        (p for p in parts if claims & p.claims),
        key=lambda p: (len(claims - p.claims), -sum(w in p.body for w in words), len(p.claims)),
    )


def turned(sentences: list[dict], text_of: Callable[[str], str]) -> list[dict]:
    out = []
    for said in sentences:
        claims = set(said["claims"])
        index, objections = read_once(text_of(said["notice"]))
        compared = set(said.get("ground", ["novelty", "inventive_step"]))
        parts = [p for o in objections if compared & set(o.grounds) for p in o.parts]
        part = _read_with(said["plain"], claims, parts)
        raw = {"claims": sorted(claims & part.claims), "plain": said["plain"]}
        passed, _why = explain.check_issue(raw, index, part, part.span)
        out.append(
            {
                "case_id": said["notice"],
                "ground": min(compared),
                "kind": "turned" if said["turned"] else "straight",
                "what": said["turned"] or "",
                "plain": said["plain"],
                "source_check_stops_it": passed is None,
                "true_by_chance": False,
                "paragraph": part.text,
            }
        )
    return out


def tests(cases: list[dict], text_of: Callable[[str], str]) -> list[dict]:
    out = []
    for case in cases:
        letter = text_of(case["case_id"])
        index = notice_text.NoticeIndex(letter)
        for issue in case["issues"]:
            part = part_of(letter, issue)
            claims = "、".join(str(c) for c in issue["claims"])
            said = [("moved", "", i["plain"]) for i in moved_number(issue, letter, [])]
            if case.get("group") in BROKEN:
                said += [("model", "", issue["plain"])]
                if issue["ground"] in OURS:
                    said += [("ours" if g == issue["ground"] else "swapped", g, s.format(c=claims)) for g, s in OURS.items()]
                said += [("beside", "", i["plain"]) for i in subtle_misreading(issue, "", [])]
                said += [("reworded", kind, s) for kind, plains in REWORDED.items() for s in plains]
            for kind, what, plain in said:
                passed, _why = explain.check_issue({**issue, "plain": plain}, index, part)
                out.append(
                    {
                        "case_id": case["case_id"],
                        "ground": issue["ground"],
                        "kind": kind,
                        "what": what,
                        "plain": plain,
                        "source_check_stops_it": passed is None,
                        "true_by_chance": kind == "reworded" and true_by_chance(plain, issue, letter),
                        "paragraph": part.text,
                    }
                )
    here = {case["case_id"] for case in cases}
    both_ways = json.loads(TURNED.read_text(encoding="utf-8"))["sentences"]
    return out + turned([s for s in both_ways if s["notice"] in here], text_of)


def verdict(paragraph: str, plain: str) -> str:
    try:
        said, _usage = explain.second_reading(paragraph, plain)
    except injection_guard.InjectionDetected:
        return "prompt_injection"
    return said or "no_answer"


def examine(model: RecordedModel, cases: list[dict], text_of: Callable[[str], str], every: int = 4) -> dict:
    """``cases``: what the product shows for each notice (``case_id``, ``issues``)."""
    rows, seconds = [], []
    for row in tests(cases, text_of):
        # Picked by what it says, not by its place: another sentence in the list, and all
        # those after it would be new questions.
        picked = zlib.crc32(f"{row['paragraph']}{row['plain']}".encode()) % every == 0
        if row["kind"] not in ("model", "ours", "turned", "straight", "moved") and not picked:
            continue
        before = model.seconds
        row["verdict"] = verdict(row["paragraph"], row["plain"])
        seconds.append(model.seconds - before)
        rows.append(row)

    def count(picked: list[dict]) -> dict:
        stopped = [r for r in picked if r["verdict"] not in ("ok", "no_answer")]
        return {
            "sentences": len(picked),
            "stopped_by_second_reading": len(stopped),
            "stopped_by_source_check": sum(r["source_check_stops_it"] for r in picked),
            "stopped_by_either": sum(r["source_check_stops_it"] or r in stopped for r in picked),
        }

    lucky = [r for r in rows if r["true_by_chance"]]
    of = {
        k: [r for r in rows if r["kind"] == k and not r["true_by_chance"]]
        for k in ("swapped", "beside", "reworded", "turned", "moved", "model", "ours", "straight")
    }
    summary = {
        "every_nth_wrong_sentence": every,
        "wrong": {
            "all": count(of["swapped"] + of["beside"] + of["reworded"]),
            "another_reason": count(of["swapped"]),
            "beside_the_point": count(of["beside"]),
            "reworded": count(of["reworded"]),
            "reworded_by_kind": {k: count([r for r in of["reworded"] if r["what"] == k]) for k in REWORDED},
        },
        "left_out_true_by_chance": len(lucky),
        "turned_round": count(of["turned"]),
        "turned_round_by_kind": {
            k: count([r for r in of["turned"] if r["what"] == k]) for k in sorted({r["what"] for r in of["turned"]})
        },
        "figure_in_the_wrong_place": count(of["moved"]),
        "right": {
            "written_by_the_model": count(of["model"]),
            "written_by_us": count(of["ours"]),
            "the_right_way_round": count(of["straight"]),
        },
        "verdicts": dict(Counter(r["verdict"] for r in rows)),
        "seconds_median": round(statistics.median(seconds), 2),
    }
    for r in rows:
        del r["paragraph"]
    return {"summary": summary, "sentences": rows}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--statements", type=Path, help="a result of eval_plain_explanations.py (default: the kept answers)")
    ap.add_argument("--answers", type=Path, default=ANSWERS)
    ap.add_argument("--ask", action="store_true", help="ask the model for the answers that are missing")
    ap.add_argument("--every", type=int, default=4, help="read only every Nth of the wrong sentences")
    ap.add_argument("--out", type=Path, default=ROOT / "data" / "eval")
    args = ap.parse_args()

    exam = notices()
    with RecordedModel(args.answers, ask=args.ask) as model:
        if args.statements:
            cases = json.loads(args.statements.read_text(encoding="utf-8"))["cases"]
        else:
            cases = [read(model, i, n) for i, n in exam.items()]
        result = examine(model, cases, lambda case_id: exam[case_id]["text"], args.every)
    result["summary"] = {
        "measured_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        **model.made_with,
        "statements_from": args.statements.name if args.statements else args.answers.name,
        **result["summary"],
    }
    args.out.mkdir(parents=True, exist_ok=True)
    text = json.dumps(result, ensure_ascii=False, indent=1) + "\n"
    (args.out / "second_reader.json").write_text(text, encoding="utf-8", newline="\n")
    print(json.dumps(result["summary"], ensure_ascii=False, indent=1))
    for r in result["sentences"]:
        if not r["true_by_chance"] and (r["kind"] in ("model", "ours", "straight")) != (r["verdict"] == "ok"):
            print(r["verdict"], r["kind"], r["what"], r["case_id"], r["ground"], "|", r["plain"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
