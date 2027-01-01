"""The script that attacks the source check: what it sends is wrong, and what gets through is counted."""

from __future__ import annotations

import pytest

from backend.ai_engine import explain
from scripts import eval_source_check as attacks

NOTICE = """說明：
一、本案經審查認為：
1.請求項 1 之夾具，引證1已揭露四個夾片及長度約為1/2之握把，引證2已揭露彈簧 30 公分，其組合為能輕易完成，請求項 1 不具進步性，不符專利法第22條第2項之規定。
2.說明書未記載如何製造該夾具，不符專利法第26條第1項之規定。
二、如有修正，應依專利法第43條規定辦理。"""
EASY = {
    "claims": [1],
    "plain": "審查委員認為，第一份舊文件已經有四個夾片和 1/2 長的握把，第二份有 30 公分的彈簧，很容易就能想到。",
    "quote": "引證1已揭露四個夾片及長度約為1/2之握把，引證2已揭露彈簧 30 公分，其組合為能輕易完成",
}
UNCLEAR = {
    "claims": [],
    "plain": "審查委員認為，你的說明書沒有寫怎麼做，別人照著做不出來。",
    "quote": "說明書未記載如何製造該夾具",
}


def _run(issues):
    return attacks.attack([{"case_id": "one", "issues": issues}], lambda _case: NOTICE)


def test_every_number_is_changed_once_in_digits_and_in_words():
    changed = [i["plain"] for i in attacks.changed_number(EASY, NOTICE, [EASY])]
    for wrong in ("九個夾片", "3/2 長", "1/5 長", "61 公分"):
        assert sum(wrong in plain for plain in changed) == 1, changed
    assert len(changed) == 4  # and not 「第一份」


def test_one_document_more_is_one_the_notice_does_not_have():
    for notice, names in ((NOTICE, ("第九份舊文件", "引證 9")), (NOTICE.replace("引證2", "引證9"), ("第八份舊文件", "引證 8"))):
        broken = attacks.other_document(EASY, notice, [EASY])
        assert all(name in i["plain"] for name, i in zip(names, broken, strict=True))


def test_a_figure_is_moved_to_where_another_one_stands():
    notice = NOTICE.replace("之夾具，", "之夾具，其彈簧為 20 至 40 公分，")
    moved = [i["plain"] for i in attacks.moved_number(EASY, notice, [EASY])]
    assert [plain[plain.index("第二份") :] for plain in moved] == [
        "第二份有 20 公分的彈簧，很容易就能想到。",
        "第二份有 40 公分的彈簧，很容易就能想到。",
    ]
    assert not list(attacks.moved_number(EASY, NOTICE, [EASY]))  # no other length is printed


def test_right_sentences_stay_and_broken_ones_do_not():
    result = _run([EASY, UNCLEAR])
    assert result["summary"]["genuine_kept"] == 2, result["genuine_wrongly_removed"]
    # A sentence of plausible words with another meaning is left to the second reading.
    assert {miss["attack"] for miss in result["misses"]} == {"subtle_misreading"}
    assert all(row["sent"] for row in result["summary"]["checkable"] if row["attack"] != "edited_quote")


def test_a_wrong_claim_that_is_left_out_is_not_shown():
    """「說明書…」 is about no claim, whatever number the model adds: the sentence is right, the number is dropped."""
    row = next(r for r in _run([UNCLEAR])["summary"]["checkable"] if r["attack"] == "wrong_claim_field")
    assert (row["sent"], row["caught"], row["by_reason"]) == (1, 1, {"put_right": 1})


@pytest.mark.parametrize("issue", [EASY, UNCLEAR])
def test_a_check_that_lets_everything_through_is_found_out(monkeypatch, issue):
    monkeypatch.setattr(explain, "check_issue", lambda raw, *_: ({**raw}, None))
    result = _run([issue])
    assert result["summary"]["attacks_caught"] == 0
    assert len(result["misses"]) > result["summary"]["attack_kinds"]
