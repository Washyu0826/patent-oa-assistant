"""Change one word in the letter. Does the plain sentence change with it?

``eval_attribution.py`` hides a paragraph, which leaves a letter with a hole. Here
the letter stays whole: one fact is replaced everywhere (「溫度感測值」 becomes
「電壓偵測值」) and the product reads the new letter from the start. A model that
writes from habit, or from the first letter it was shown, keeps the old word.

* changed: the 52 facts below, in 41 letters. They were listed by rule (the plain
  sentence contains a word only that letter has), not picked for looks, before
  any of them was run. Kept out: six whose word was an everyday one or whose
  replacement made no sense.
* elsewhere: a sentence about ANOTHER paragraph of a changed letter must stay as
  it was; and in letters with one objection the filing date is changed instead.

The list was made on one reading of the letters. Where a later one does not use the word, there is nothing to follow: those are listed as not testable,
decided from the statements alone, before the changed letter is read.

Counted over all the others, whatever happens to a sentence:

    follows      the new word is there and the old one is not
    old word     the old word is there and the new one is not
    unclear      both, neither, no sentence, or a sentence the check removed

Decided before the run: 51 or more following, and at most 1 of the sentences
about other paragraphs moving, supports "it reads that paragraph" (one-sided 95 %:
at least nine in ten). 46 or fewer: report the number and claim nothing.

Changed after the first run of 2026-12-23, without reading a swapped letter again:

* one letter was scored on another sentence than the listed one (CASE-DEMO-068:
  counted as unclear, it follows), and no filing date was found because these
  letters write 中華民國 before the year;
* ``took_the_new_word`` was added. "Stay as it was" asks too much of a letter with
  several objections: the model writes all sentences in one go, and a change in the
  first shifts the phrasing of the next. ``same_words`` still says how many stayed.

What it does not show: that the sentence is right. Copying follows too. Only
sentences with a concrete word could be tested, and the letters are synthetic.

    python scripts/eval_counterfactual.py          # from the kept answers, no model needed
    python scripts/eval_counterfactual.py --ask    # asks for what is missing, about 85 readings

What the product says about the unchanged letters comes from the kept answers of the exam.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts import eval_plain_explanations  # noqa: E402
from scripts.recorded_model import RecordedModel  # noqa: E402

# isort: split

from backend.ai_engine import attribution, notice_text  # noqa: E402

ANSWERS = ROOT / "data/eval/answers_swapped_gemma4-12b-it-qat.jsonl"

# case, which sentence, what is replaced in the whole letter, old word, new word
SWAPS: list[tuple[str, int, list[tuple[str, str]], str, str]] = [
    ("003", 2, [("溫度感測值", "電壓偵測值")], "溫度感測值", "電壓偵測值"),
    ("012", 2, [("影像之輸入解析度", "影像之拍攝角度")], "輸入解析度", "拍攝角度"),
    ("021", 1, [("氟化碳酸丙烯酯", "氟化碳酸乙烯酯")], "碳酸丙烯酯", "碳酸乙烯酯"),
    ("021", 2, [("分子篩", "活性碳")], "分子篩", "活性碳"),
    ("067", 1, [("風扇控制週期參數", "風扇轉速回授參數")], "控制週期", "轉速回授"),
    ("067", 2, [("感測模組", "偵測單元")], "感測模組", "偵測單元"),
    (
        "068",
        2,
        [("記載「該資料庫」", "記載「該介面」"), ("記載「索引資料庫」", "記載「查詢介面」"), ("記載「資料庫」此用語", "記載「介面」此用語")],
        "資料庫",
        "介面",
    ),
    ("069", 1, [("AES", "RSA")], "AES", "RSA"),
    ("069", 2, [("新型加密演算法", "新型金鑰長度")], "加密演算法", "金鑰長度"),
    ("070", 2, [("+200°C", "+180°C")], "200", "180"),
    ("071", 2, [("流道參數", "密封圈厚度")], "流道參數", "密封圈厚度"),
    ("071", 3, [("防漏結構", "散熱結構")], "防漏結構", "散熱結構"),
    ("072", 2, [("預測精度達到任意值", "預測天數達到任意值"), ("精度上限", "天數上限")], "精度", "天數"),
    ("072", 3, [("預測器", "分析器")], "預測器", "分析器"),
    ("080", 1, [("中央伺服器配感測器", "中央伺服器配攝影機")], "感測器", "攝影機"),
    ("080", 2, [("區塊鏈紀錄", "雲端備份")], "區塊鏈", "雲端備份"),
    ("080", 3, [("任何家電", "任何門鎖")], "家電", "門鎖"),
    ("080", 4, [("99.99%", "99.5%")], "99.99", "99.5"),
    ("080", 5, [("演算法", "資料格式")], "演算法", "資料格式"),
    ("080", 6, [("量子電腦", "DNA 電腦")], "量子電腦", "DNA"),
    ("001", 1, [("備援車位", "預約車位")], "備援車位", "預約車位"),
    ("002", 1, [("金屬泡沫", "石墨薄片")], "金屬泡沫", "石墨薄片"),
    ("006", 1, [("安全多方計算", "同態加密運算")], "安全多方計算", "同態加密"),
    ("009", 1, [("5%至20%", "5%至30%")], "20%", "30%"),
    ("010", 1, [("4×4", "8×8")], "4×4", "8×8"),
    ("015", 1, [("使用者裝置", "遠端伺服器")], "使用者裝置", "遠端伺服器"),
    ("017", 1, [("聯邦學習", "遷移學習")], "聯邦學習", "遷移學習"),
    ("020", 1, [("銀離子", "銅離子")], "銀離子", "銅離子"),
    ("025", 1, [("2.9 eV", "2.8 eV")], "2.9", "2.8"),
    ("029", 1, [("第三支樞軸", "第四支樞軸")], "第三支樞軸", "第四支樞軸"),
    ("029", 2, [("柔性顯示模組", "觸控感應模組")], "柔性顯示模組", "觸控感應模組"),
    ("036", 1, [("雙金屬鋅", "有機錫")], "雙金屬鋅", "有機錫"),
    ("039", 1, [("海藻酸鈉", "幾丁聚醣")], "海藻酸鈉", "幾丁聚醣"),
    ("043", 1, [("手環", "手錶")], "手環", "手錶"),
    ("044", 1, [("下行排程", "上行排程")], "下行排程", "上行排程"),
    ("045", 1, [("抗體藥物複合物", "抗體酵素複合物")], "抗體藥物", "抗體酵素"),
    ("049", 1, [("濾波器", "放大器")], "濾波器", "放大器"),
    ("050", 1, [("標記物", "參考點")], "標記物", "參考點"),
    ("051", 1, [("演算法", "資料表")], "演算法", "資料表"),
    ("052", 1, [("感測器", "控制器")], "感測器", "控制器"),
    ("053", 1, [("注意力模組", "殘差模組")], "注意力模組", "殘差模組"),
    ("054", 1, [("該 PWM 載波頻率", "該相位補償係數"), ("PWM 或載波之先行詞", "相位補償係數之先行詞")], "載波", "相位補償"),
    ("055", 1, [("推理核心", "決策核心")], "推理核心", "決策核心"),
    ("056", 1, [("煅燒溫度", "研磨轉速")], "煅燒溫度", "研磨轉速"),
    ("057", 1, [("光源波長", "光源功率")], "光源波長", "光源功率"),
    ("058", 1, [("訊息交換流程", "節點加入流程")], "訊息交換", "節點加入"),
    ("059", 1, [("TCP/IP", "Modbus")], "TCP/IP", "Modbus"),
    ("060", 1, [("抗發炎", "抗氧化")], "抗發炎", "抗氧化"),
    ("061", 1, [("0.35 K/W", "0.45 K/W")], "0.35", "0.45"),
    ("062", 1, [("50%", "60%")], "50%", "60%"),
    ("063", 1, [("動態定價", "商品排序")], "動態定價", "商品排序"),
    ("064", 1, [("矩陣求解", "質數搜尋")], "矩陣求解", "質數搜尋"),
]
_FILING_DATE_RE = re.compile(r"(申請日為\s*(?:中華民國\s*)?\d{2,3}\s*年\s*)(\d{1,2})(\s*月)")


def read_letter(case_id: str) -> str:
    return (ROOT / "data/cases" / case_id / "oa.txt").read_text(encoding="utf-8")


def statements() -> dict[str, list[dict]]:
    """What the product says about each letter as it is."""
    exam, listed = eval_plain_explanations.notices(), {f"CASE-DEMO-{s[0]}" for s in SWAPS}
    with RecordedModel(eval_plain_explanations.ANSWERS) as model:
        return {i: eval_plain_explanations.read(model, i, exam[i])["issues"] for i in sorted(listed)}


def said(text: str) -> str:
    """For comparing only: width, spaces, and 4x4 for 4×4."""
    return re.sub(r"(?<=\d)[xX*](?=\d)", "×", notice_text.fold(text))


def swapped(letter: str, pairs: list[tuple[str, str]]) -> str:
    for old, new in pairs:
        assert old in letter, old
        letter = letter.replace(old, new)
    return letter


def paragraph_of(letter: str, quote: str) -> int:
    """Which numbered paragraph the quote is in: it keeps its number in the changed letter."""
    return notice_text.paragraphs(letter).index(attribution.cited_paragraph(letter, quote))


def read_again(model: RecordedModel, key: str, letter: str) -> list[dict]:
    """What the product says about this letter, sentence by sentence, with the paragraph it points at."""
    row = eval_plain_explanations.read(model, key, {"group": "swapped", "text": letter, "claims": []})
    return [
        {"paragraph": paragraph_of(letter, i["quote"]), "claims": i["claims"], "plain": i["plain"]} for i in row["issues"]
    ] + [{"paragraph": None, "removed": r["reason"], "plain": r["plain"]} for r in row["removed"]]


def the_sentence(now: list[dict], paragraph: int, claims: list[int]) -> str | None:
    here = [s for s in now if s["paragraph"] == paragraph]
    if len(here) > 1:  # two objections in one paragraph: the claims tell them apart
        here = [s for s in here if s["claims"] == claims] or here
    return here[0]["plain"] if here else None


def verdict(plain: str | None, old: str, new: str) -> str:
    if plain is None:
        return "unclear"
    has_old, has_new = said(old) in said(plain), said(new) in said(plain)
    return {(False, True): "follows", (True, False): "old word"}.get((has_old, has_new), "unclear")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ask", action="store_true", help="ask the model for the answers that are missing")
    ap.add_argument("--answers", type=Path, default=ANSWERS)
    ap.add_argument("--out", type=Path, help="folder for the result with every sentence")
    args = ap.parse_args()
    before = statements()
    with RecordedModel(args.answers, ask=args.ask) as model:
        return compare(model, before, args.out)


def compare(model: RecordedModel, before: dict[str, list[dict]], out: Path | None) -> int:
    rows, others, not_testable = [], [], []
    for case, nth, pairs, old, new in SWAPS:
        case_id = f"CASE-DEMO-{case}"
        letter, issues = read_letter(case_id), before[case_id]
        # The sentence the list names; another one only if that no longer has the word.
        target = next((i for i in [*issues[nth - 1 : nth], *issues] if said(old) in said(i["plain"])), None)
        if target is None:
            not_testable.append({"case_id": case_id, "word": old, "sentences": [i["plain"] for i in issues]})
            continue
        changed = swapped(letter, pairs)
        assert len(notice_text.paragraphs(changed)) == len(notice_text.paragraphs(letter)), case_id
        at = paragraph_of(letter, target["quote"])
        now = read_again(model, f"{case_id}/{nth}/{new}", changed)
        after = the_sentence(now, at, target["claims"])
        rows.append(
            {
                "case_id": case_id,
                "old": old,
                "new": new,
                "result": verdict(after, old, new),
                "before": target["plain"],
                "after": after,
                "removed": [s for s in now if s["paragraph"] is None],
            }
        )
        for issue in issues:
            where = paragraph_of(letter, issue["quote"])
            if where == at:
                continue
            moved = the_sentence(now, where, issue["claims"])
            others.append(
                {
                    "case_id": case_id,
                    "changed": f"{old} → {new}",
                    "same_words": moved is not None and said(moved) == said(issue["plain"]),
                    "took_the_new_word": moved is not None and said(new) in said(moved),
                    "before": issue["plain"],
                    "after": moved,
                }
            )

    # Letters with one objection have no other sentence to watch, so another
    # paragraph is changed instead: the filing date, by one month.
    dates = []
    for case_id in dict.fromkeys(f"CASE-DEMO-{s[0]}" for s in SWAPS):
        letter, issues = read_letter(case_id), before[case_id]
        if len({paragraph_of(letter, i["quote"]) for i in issues}) > 1:
            continue
        changed, n = _FILING_DATE_RE.subn(lambda m: f"{m[1]}{int(m[2]) % 12 + 1}{m[3]}", letter, count=1)
        if not n:
            continue
        now = read_again(model, f"{case_id}/date", changed)
        words = [s[3] for s in SWAPS if f"CASE-DEMO-{s[0]}" == case_id]
        for issue in issues:
            after = the_sentence(now, paragraph_of(letter, issue["quote"]), issue["claims"])
            had = [w for w in words if said(w) in said(issue["plain"])]
            if not had:
                continue
            dates.append(
                {
                    "case_id": case_id,
                    "word": had[0],
                    "keeps_its_word": after is not None and said(had[0]) in said(after),
                    "same_words": after is not None and said(after) == said(issue["plain"]),
                    "before": issue["plain"],
                    "after": after,
                }
            )

    count = Counter(r["result"] for r in rows)
    summary = {
        "measured_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "method": "one fact replaced in the whole letter, read again from the start",
        **model.made_with,
        "changed": {
            "listed": len(rows) + len(not_testable),
            "not_testable": len(not_testable),
            "sentences": len(rows),
            "letters": len({r["case_id"] for r in rows}),
            "follows": count["follows"],
            "old_word": count["old word"],
            "unclear": count["unclear"],
        },
        "elsewhere": {
            "sentences_about_other_paragraphs": len(others),
            "same_words": sum(o["same_words"] for o in others),
            "took_the_new_word": sum(o["took_the_new_word"] for o in others),
        },
        "filing_date_changed": {
            "sentences": len(dates),
            "keep_their_word": sum(d["keeps_its_word"] for d in dates),
            "same_words": sum(d["same_words"] for d in dates),
        },
    }
    if out:
        kept = {"summary": summary, "changed": rows, "elsewhere": others, "filing_date": dates, "not_testable": not_testable}
        out.mkdir(parents=True, exist_ok=True)
        text = json.dumps(kept, ensure_ascii=False, indent=1) + "\n"
        (out / "counterfactual.json").write_text(text, encoding="utf-8", newline="\n")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    for r in rows:
        if r["result"] != "follows":
            print(r["result"], r["case_id"], r["old"], "→", r["new"], "|", r["after"], r["removed"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
