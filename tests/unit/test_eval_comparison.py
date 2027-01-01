"""The scoring behind the numbers for the comparison table (scripts/eval_comparison.py)."""

import importlib.util
import sys
from pathlib import Path

import pytest

_PATH = Path(__file__).resolve().parents[2] / "scripts" / "eval_comparison.py"
_spec = importlib.util.spec_from_file_location("eval_comparison", _PATH)
ev = sys.modules[_spec.name] = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ev)

DISCLOSES = "引證1第3圖已揭示傘骨及握把。"
LACKS = "惟引證1未揭示設置於握把之卡榫。"
KEY = [
    ev.Cell("傘骨", 1, True, DISCLOSES, "第3圖", "傘骨"),
    ev.Cell("握把", 1, True, DISCLOSES, "第3圖", "握把"),
    ev.Cell("卡榫", 1, False, LACKS, None, "設置於握把之卡榫"),
]


def _shown(feature, has, sentence, where=None, document=1):
    return ev.Cell(feature, document, has, sentence, where)


def test_a_cell_is_right_if_the_key_says_the_same():
    result = ev.score([_shown("傘骨", True, DISCLOSES, "第3圖"), _shown("設置於握把之卡榫", False, LACKS)], KEY, [])
    assert (result["right"], result["found"], result["wrong"]) == (2, 2, [])
    assert [m["feature"] for m in result["missed"]] == ["握把"]
    assert (result["conceded"], result["conceded_in_a_row"]) == (1, 1)
    assert [p["is"] for p in result["places"]] == ["right"]


def test_one_row_can_show_several_features_of_the_key():
    result = ev.score([_shown("傘骨及握把", True, DISCLOSES)], KEY, [])
    assert (result["shown"], result["right"], result["found"]) == (1, 1, 2)
    assert [p["is"] for p in result["places"]] == ["left_open", "left_open"]


@pytest.mark.parametrize(
    ("cell", "why"),
    [
        (_shown("卡榫", True, LACKS), "opposite"),
        (_shown("傘骨", True, DISCLOSES, document=2), "not_in_key"),
        (_shown("傘骨", True, LACKS), "not_in_key"),
        (_shown("傘柄", True, DISCLOSES), "not_in_key"),
        (_shown("", True, DISCLOSES), "not_in_key"),
    ],
)
def test_what_is_not_in_the_key_is_wrong(cell, why):
    result = ev.score([cell], KEY, [])
    assert [w["why"] for w in result["wrong"]] == [why]
    assert (result["right"], result["found"]) == (0, 0)


def test_a_concession_that_is_only_quoted_counts_apart():
    result = ev.score([], KEY, [_shown("", False, "惟引證1未揭示設置於握把之卡榫")])
    assert (result["conceded_in_a_row"], result["conceded_quoted"]) == (0, 1)
    assert "卡榫" not in [m["feature"] for m in result["missed"]]


def test_the_wrong_place_is_not_taken_for_an_open_one():
    result = ev.score([_shown("傘骨", True, DISCLOSES, "第5圖")], KEY, [])
    assert [p["is"] for p in result["places"]] == ["wrong"]


def test_the_total_gives_shares_with_their_intervals():
    one = ev.score([_shown("傘骨", True, DISCLOSES), _shown("卡榫", True, LACKS)], KEY, [])
    summed = ev.total([one, one])
    assert summed["shown_cells_that_are_right"] == {"n": 2, "of": 4, "percent": 50.0, "interval_95": [15.0, 85.0]}
    assert summed["opposite_cells"] == 2
    assert ev.total([ev.score([], [], [])])["shown_cells_that_are_right"] == {"n": 0, "of": 0}


# --- What needs no model ------------------------------------------------------

NOTICE = {
    "text": (
        "（一）請求項1至2不符專利法第22條第2項之規定。\n"
        "引證1第3圖已揭示傘骨及握把。惟引證1未揭示卡榫。引證2第5圖已揭示卡榫。"
        "引證1及引證2同屬雨傘之技術領域，有動機結合引證1及引證2。\n"
    ),
    "objections": [
        {
            "starts_with": "請求項1至2不符",
            "claims": [1, 2],
            "kind": "inventive_step",
            "combined": [1, 2],
            "why": ["引證1及引證2同屬雨傘之技術領域，有動機結合引證1及引證2。"],
            "cells": [
                {"feature": f, "document": d, "has": h, "sentence": s, "where": w, "wording": f}
                for f, d, h, s, w in (
                    ("傘骨", 1, True, "引證1第3圖已揭示傘骨及握把。", "第3圖"),
                    ("卡榫", 1, False, "惟引證1未揭示卡榫。", None),
                    ("卡榫", 2, True, "引證2第5圖已揭示卡榫。", "第5圖"),
                )
            ],
        }
    ],
}


def _read(notice):
    objections = ev.notice_text.objections_in(notice["text"])
    return objections, ev.compare.points(objections, ev.notice_text.NoticeIndex(notice["text"]))


def test_the_check_is_tried_with_the_key_and_with_the_key_made_wrong():
    _objections, points = _read(NOTICE)
    result = ev.check_alone(points, NOTICE)
    assert [c["passed"] for c in result["right"]] == [True, True, True]
    assert {(c["kind"], c["feature"], c["document"], c["has"]) for c in result["wrong"]} == {
        ("opposite", "傘骨", 1, False),
        ("opposite", "卡榫", 1, True),
        ("opposite", "卡榫", 2, False),
        ("another_document", "傘骨", 0, True),
        ("another_document", "傘骨", 2, True),
        ("another_document", "卡榫", 0, True),
        # 「引證2未揭示卡榫」 made of the sentence about 引證1, and the other way round
        ("another_document", "卡榫", 2, False),
        ("another_document", "卡榫", 1, True),
        # What the key says of the document elsewhere (卡榫 of 引證1, 傘骨 of 引證1) is no wrong cell.
        ("another_feature", "卡榫", 1, True),
        ("another_feature", "傘骨", 1, False),
        ("another_feature", "傘骨", 2, True),
    }
    assert not any(c["passed"] for c in result["wrong"])
    assert (result["conceded"], result["read_by_rules"]) == (1, 1)
    total = ev.total_check([result])
    assert total["right_cells_let_through"]["n"] == 3
    assert total["wrong_cells_stopped"]["opposite"]["percent"] == 100.0


def test_a_sentence_the_rules_lose_counts_as_not_let_through():
    lost = {**NOTICE, "objections": [{**NOTICE["objections"][0], "cells": [{**NOTICE["objections"][0]["cells"][0], "sentence": "沒有這一句。"}]}]}
    _objections, points = _read(NOTICE)
    assert [c["passed"] for c in ev.check_alone(points, lost)["right"]] == [False]


def test_what_the_page_states_as_facts_is_held_against_the_key():
    objections, _points = _read(NOTICE)
    result = ev.read_by_rules(NOTICE, objections)
    [read] = result["objections"]
    assert (read["found"], read["claims_right"], read["kind_right"], read["documents_right"]) == (True,) * 4
    assert (read["reasons_in_key"], read["reasons_found"], result["extra"]) == (1, 1, [])

    [read] = ev.read_by_rules(NOTICE, [])["objections"]
    assert (read["found"], read["claims_right"], read["kind_right"], read["documents_right"]) == (False,) * 4
    made_up = ev.read_by_rules({**NOTICE, "objections": []}, objections)
    assert [e["claims"] for e in made_up["extra"]] == [[1, 2]]
    assert ev.total_read([result, made_up])["objections_made_up"] == 1
