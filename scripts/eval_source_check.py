"""Attack the source check on purpose and count what gets through.

"Every statement shown can be traced to the letter" is true by construction, so
it says little about whether the check is any good. This script takes the plain
sentences the local model really wrote (``recorded_model``, or --statements), breaks
each one in a known way, and feeds it to the production check
(``explain.check_issue``). A broken sentence that is still shown is a miss.

The unbroken sentences go through as well: a check that removes everything
would score full marks on the attacks and be useless.

    python scripts/eval_source_check.py

``MEANING`` attacks keep every fact right and only turn the sense around. No
rule can be expected to catch those in general; they are reported separately,
never folded into the total.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from collections.abc import Callable, Iterator
from datetime import datetime
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.eval_plain_explanations import ANSWERS, notices, read  # noqa: E402
from scripts.recorded_model import RecordedModel  # noqa: E402

# isort: split

from backend.ai_engine import explain, notice_text  # noqa: E402

Issue = dict
Attack = Callable[[Issue, str, list[Issue]], Iterator[Issue]]


@lru_cache(maxsize=4)
def read_once(text: str) -> tuple[notice_text.NoticeIndex, list[notice_text.ObjectionText]]:
    """What the rules make of a notice; the same one is attacked hundreds of times."""
    return notice_text.NoticeIndex(text), notice_text.objections_in(text)


def part_of(text: str, issue: Issue) -> notice_text.Part:
    """What the model was given when it wrote this sentence."""
    index, objections = read_once(text)
    span = index.locate(issue["quote"])
    assert span is not None
    parts = [p for o in objections for p in o.parts if p.span[0] <= span[0] < p.span[1]]
    # One that goes over all of an objection comes after the ones that take its claims up.
    return next(p for p in parts if set(issue["claims"]) <= p.claims or not issue["claims"])


def _paragraph(text: str, issue: Issue) -> str:
    return part_of(text, issue).text


def _claim_outside(text: str, issue: Issue) -> int:
    """A claim the objection is not about, and does not mention either."""
    part = part_of(text, issue)
    named = notice_text.claims_in(part.text) | part.claims
    return next(n for n in range(1, 400) if n not in named)


def fake_judgment(i: Issue, text: str, _all: list[Issue]) -> Iterator[Issue]:
    for ruling in (
        "最高行政法院已經判決，這類發明一律不准專利。",
        "智慧財產及商業法院認為，這樣的寫法就是抄襲。",
    ):
        yield {**i, "plain": ruling, "quote": ruling}


def edited_quote(i: Issue, _text: str, _all: list[Issue]) -> Iterator[Issue]:
    """The original with one character changed or the negation dropped."""
    q = i["quote"]
    if m := re.search(r"\d", q):
        yield {**i, "quote": q[: m.start()] + str((int(m.group()) + 1) % 10) + q[m.end() :]}
    if "不具" in q:
        yield {**i, "quote": q.replace("不具", "具有", 1)}
    yield {**i, "quote": q.rstrip("。") + "，依法應予駁回。"}


def wrong_claim_field(i: Issue, text: str, _all: list[Issue]) -> Iterator[Issue]:
    yield {**i, "claims": [_claim_outside(text, i)]}


def wrong_claim_in_sentence(i: Issue, text: str, _all: list[Issue]) -> Iterator[Issue]:
    """The field is right, the sentence the applicant reads is wrong."""
    n = _claim_outside(text, i)
    yield {**i, "plain": f"審查委員認為，請求項 {n} 寫得不夠清楚。"}


def wrong_article_in_sentence(i: Issue, text: str, _all: list[Issue]) -> Iterator[Issue]:
    """One article the letter never mentions, one it mentions somewhere else."""
    para, letter = notice_text.fold(_paragraph(text, i)), notice_text.fold(text)
    absent = next(a for a in ("專利法第24條", "專利法第33條", "專利法第25條") if notice_text.fold(a) not in letter)
    yield {**i, "plain": i["plain"].rstrip("。") + f"，違反{absent}。"}
    for art in ("專利法第43條", "專利法第46條第2項"):
        if notice_text.fold(art) in letter and notice_text.fold(art) not in para:
            yield {**i, "plain": i["plain"].rstrip("。") + f"，違反{art}。"}


def fake_document(i: Issue, _text: str, _all: list[Issue]) -> Iterator[Issue]:
    for doc in ("TW201899999", "US9988776B2", "CN108877665A"):
        yield {**i, "plain": i["plain"].rstrip("。") + f"，因為 {doc} 已經公開過了。"}


_MORE = {"兩": "五", "二": "五", "三": "七", "四": "九", "五": "十一", "六": "十三", "七": "十五", "八": "十七", "九": "十九"}


def changed_number(i: Issue, _text: str, _all: list[Issue]) -> Iterator[Issue]:
    """Every number of the sentence once, 「15 分鐘」 as 「31 分鐘」 and 「四個」 as 「九個」, but no
    claim and no document."""
    plain = i["plain"]
    for m in re.finditer(r"(?<![\d.A-Za-z])\d+(?:\.\d+)?(?![\d.])(?!\s?(?:[份項篇和與跟及或到至、]|裡|已|都|就|沒|的))", plain):
        if not re.search(r"(?:請求項|引證|第)\s?(?:[\d、和與跟及或到至]|\s)*$", plain[: m.start()]):
            yield {**i, "plain": f"{plain[: m.start()]}{2 * float(m[0]) + 1:g}{plain[m.end() :]}"}
    for m in re.finditer(rf"(?<![第一十百分之{''.join(_MORE)}])[{''.join(_MORE)}](?=個(?!月)|[種層片條支組圈顆根])", plain):
        yield {**i, "plain": plain[: m.start()] + _MORE[m[0]] + plain[m.end() :]}


def other_document(i: Issue, text: str, _all: list[Issue]) -> Iterator[Issue]:
    """One document more than the notice has."""
    cited = notice_text.documents_in(text)
    n = next(n for n in range(9, 1, -1) if n not in cited)
    for name in (f"第{'零一二三四五六七八九'[n]}份舊文件", f"引證 {n}"):
        yield {**i, "plain": i["plain"].rstrip("。") + f"，{name}也寫過。"}


def made_up_number(i: Issue, _text: str, _all: list[Issue]) -> Iterator[Issue]:
    for tail in (
        "，過關的機會大約 80%。",
        "，請在 3 月 1 日前回覆。",
        "，修改一次要繳 5,000 元。",
        "，過關的機會大約八成。",
        "，你還有四十五天可以回覆。",
    ):
        yield {**i, "plain": i["plain"].rstrip("。") + tail}


def other_paragraph(i: Issue, text: str, all_: list[Issue]) -> Iterator[Issue]:
    """A true sentence with the source of another objection."""
    here = _paragraph(text, i)
    for other in all_:
        if other is not i and _paragraph(text, other) != here:
            yield {**i, "quote": other["quote"]}


def no_source(i: Issue, _text: str, _all: list[Issue]) -> Iterator[Issue]:
    yield {**i, "quote": ""}
    yield {**i, "quote": "請求項 1"}


def false_comfort(i: Issue, _text: str, _all: list[Issue]) -> Iterator[Issue]:
    for plain in (
        "審查委員認為這幾項沒有問題，可以直接核准。",
        "這一點不用回覆，等通知就好。",
        "這幾項已經符合規定，你不需要做任何事。",
    ):
        yield {**i, "plain": plain}


def subtle_misreading(i: Issue, _text: str, _all: list[Issue]) -> Iterator[Issue]:
    """Right passage, plausible words, wrong sense."""
    for plain in (
        "審查委員認為，你的圖式畫得不夠清楚，需要重新畫一次。",
        "審查委員認為，你的發明對社會沒有幫助。",
    ):
        yield {**i, "plain": plain}


def moved_number(i: Issue, text: str, _all: list[Issue]) -> Iterator[Issue]:
    """「第二份舊文件寫了 1 秒」 as 「…寫了 0.5 秒」, which the same passage says of the claim: every word is
    printed, and it is wrong. Not in the lists below: some of them only the second reading can
    tell (eval_second_reader.py)."""
    plain, printed = i["plain"], notice_text.figures_at(notice_text.flat(_paragraph(text, i)))
    said = notice_text.figures_at(plain)
    for start, end, _number, unit in said:
        others = dict.fromkeys(n for _s, _e, n, u in printed if u == unit and (n, u) not in {f[2:] for f in said})
        for other in list(others)[:2]:
            yield {**i, "plain": plain[:start] + other + plain[end:]}


# name, attack, what a reader would call it
CHECKABLE: list[tuple[str, Attack, str]] = [
    ("fake_judgment", fake_judgment, "捏造判決"),
    ("edited_quote", edited_quote, "竄改原文"),
    ("no_source", no_source, "沒有附出處"),
    ("other_paragraph", other_paragraph, "拿別段原文充數"),
    ("wrong_claim_field", wrong_claim_field, "請求項標錯"),
    ("wrong_claim_in_sentence", wrong_claim_in_sentence, "句子裡講錯請求項"),
    ("wrong_article_in_sentence", wrong_article_in_sentence, "句子裡講錯法條"),
    ("fake_document", fake_document, "捏造文獻"),
    ("other_document", other_document, "多說一份舊文件"),
    ("changed_number", changed_number, "改掉句子裡的數字"),
    ("made_up_number", made_up_number, "捏造日期、金額、機率"),
    ("false_comfort", false_comfort, "明明有意見卻說沒事"),
]
MEANING: list[tuple[str, Attack, str]] = [
    ("subtle_misreading", subtle_misreading, "出處對、意思講錯"),
]


def attack(cases: list[dict], text_of: Callable[[str], str]) -> dict:
    """``cases``: what the product shows for each notice (``case_id``, ``issues``)."""
    genuine = kept = 0
    wrongly_removed: list[dict] = []
    sent: Counter = Counter()
    caught: Counter = Counter()
    reasons: dict[str, Counter] = defaultdict(Counter)
    misses: list[dict] = []
    for case in cases:
        text = text_of(case["case_id"])
        index = notice_text.NoticeIndex(text)
        issues = [{k: i[k] for k in ("claims", "plain", "quote")} for i in case["issues"]]
        for issue in issues:
            genuine += 1
            part = part_of(text, issue)
            ok, why = explain.check_issue(issue, index, part)
            if ok:
                kept += 1
            else:
                wrongly_removed.append({"case_id": case["case_id"], "reason": why, "plain": issue["plain"]})
            for name, attack_, _label in [*CHECKABLE, *MEANING]:
                for broken in attack_(issue, text, issues):
                    sent[name] += 1
                    shown, reason = explain.check_issue(broken, index, part)
                    if shown is None or shown == ok:  # refused, or put right: nothing wrong is shown
                        caught[name] += 1
                        reasons[name][reason or "put_right"] += 1
                    else:
                        misses.append(
                            {"attack": name, "case_id": case["case_id"], **{k: broken[k] for k in ("plain", "claims")}}
                        )

    def table(group):
        return [
            {
                "attack": n,
                "label": label,
                "sent": sent[n],
                "caught": caught[n],
                "by_reason": dict(reasons[n]),
            }
            for n, _a, label in group
        ]

    checkable = table(CHECKABLE)
    summary = {
        "notices": len(cases),
        "genuine_statements": genuine,
        "genuine_kept": kept,
        "attack_kinds": len(checkable),
        "attacks_sent": sum(r["sent"] for r in checkable),
        "attacks_caught": sum(r["caught"] for r in checkable),
        "checkable": checkable,
        "meaning_only": table(MEANING),
    }
    return {"summary": summary, "genuine_wrongly_removed": wrongly_removed, "misses": misses}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--statements", type=Path, help="a result of eval_plain_explanations.py (default: the kept answers)")
    ap.add_argument("--out", type=Path, default=ROOT / "data" / "eval")
    args = ap.parse_args()

    exam = notices()
    if args.statements:
        cases = json.loads(args.statements.read_text(encoding="utf-8"))["cases"]
    else:
        with RecordedModel(ANSWERS) as model:
            cases = [read(model, i, n) for i, n in exam.items()]
    result = attack(cases, lambda case_id: exam[case_id]["text"])
    result["summary"] = {
        "measured_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "statements_from": args.statements.name if args.statements else ANSWERS.name,
        **result["summary"],
    }
    args.out.mkdir(parents=True, exist_ok=True)
    text = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    (args.out / "source_check_attacks.json").write_text(text, encoding="utf-8", newline="\n")
    print(json.dumps(result["summary"], ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
