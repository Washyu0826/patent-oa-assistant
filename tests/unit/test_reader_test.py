"""The test with people (scripts/reader_test.py): the key is right, the page does not give it
away, and the counting counts."""

from __future__ import annotations

import shutil
from datetime import date

import pytest

from backend.ai_engine import explain
from scripts import eval_plain_explanations, reader_test

NOTICES = {n["id"]: n for n in reader_test.the_test()}


@pytest.mark.parametrize("notice_id", NOTICES)
def test_the_key_says_what_the_rules_read(notice_id):
    text, asked = eval_plain_explanations.notices()[notice_id]["text"], NOTICES[notice_id]
    key = {q["about"]: q["options"][q["right"]] for q in asked["questions"]}
    last = reader_test.last_day(text, date.fromisoformat(asked["served"]))
    assert key["deadline"] == f"{last.year - 1911} 年 {last.month} 月 {last.day} 日"
    read, _meta = explain.Explainer(text, "confidential", tables=False).so_far()
    assert key["fine"] == f"第 {'、'.join(map(str, read.unchallenged_claims))} 項"
    assert not read.unread_claims


def test_both_notices_ask_the_same_and_no_place_is_always_right():
    about = [[q["about"] for q in n["questions"]] for n in NOTICES.values()]
    assert about[0] == about[1] and len(set(about[0])) == 6
    for n in NOTICES.values():
        assert all(len(set(q["options"])) == 4 for q in n["questions"])
        assert {q["right"] for q in n["questions"]} == {0, 1, 2, 3}


@pytest.mark.skipif(not shutil.which("node"), reason="the product's words are read with node")
def test_the_page_holds_no_key_and_no_text_can_break_out(monkeypatch):
    monkeypatch.setattr(reader_test, "explained", lambda *_: "<p>說明</p></script><script>alert(1)")
    page = reader_test.page()
    assert '"right"' not in page and page.count("</script>") == 1
    assert "看不出來" in page and "__ROUNDS__" not in page
    assert "審查委員在說什麼" == reader_test.words_of_the_product()["issues"]["title"]


def test_the_counting():
    key = {i: [q["right"] for q in n["questions"]] for i, n in NOTICES.items()}
    first, second = key
    cannot_tell = [4] * 6

    def person(n, with_answers, without_answers, **more):
        rounds = [
            {"notice": first, "help": True, "seconds": 120, "answers": with_answers, "sure": 4},
            {"notice": second, "help": False, "seconds": 300, "answers": without_answers, "sure": 2},
        ]
        return {"n": n, "seen_before": False, "rounds": rounds, "easier": "with", "note": ""} | more

    half = key[second][:3] + [4, 4, 4]
    lines = [person(1, key[first], cannot_tell), person(2, key[first], half, easier="same", note="「棘輪」是什麼")]
    got = reader_test.score(lines)
    assert got["with_the_explanation"]["right"]["n"] == 12 and got["with_the_explanation"]["minutes_median"] == 2
    assert got["the_notice_alone"]["right"]["n"] == 3 and got["the_notice_alone"]["could_not_tell"] == 9
    assert (got["people_better_with_it"], got["the_same"], got["better_without"]) == (2, 0, 0)
    assert got["by_question"]["deadline"] == {"with": "2/2", "without": "1/2"}
    assert got["found_easier"] == {"with": 1, "without": 0, "same": 1}
    assert got["what_they_did_not_understand"] == ["「棘輪」是什麼"]
    with pytest.raises(SystemExit):
        reader_test.score([lines[0], lines[0]])


def test_claims_read_like_a_person_would_say_them():
    assert reader_test.claims_in_words([1, 2, 3, 5]) == "1 到 3、5"
    assert reader_test.claims_in_words([10, 11]) == "10、11"
