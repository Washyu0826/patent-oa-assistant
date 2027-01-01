"""The deadline engine against somebody else's answers.

``test_deadline_tw_statute.py`` compares the engine with a second program, but we
wrote both: if we read the statute wrongly, both are wrong. Here the expected
dates come from 經濟部 appeal decisions, court judgments and the worked examples
in TIPO's own examination guidelines (tests/data/official_deadlines_tw.json,
each with its decision number, the sentence it rests on and a link). How a pair
is put to the engine: ``engine_says`` in scripts/eval_deadline_tw.py.
"""

from __future__ import annotations

import importlib.util
from collections import Counter
from datetime import date
from pathlib import Path

import pytest

_SPEC = importlib.util.spec_from_file_location(
    "eval_deadline_tw", Path(__file__).resolve().parents[2] / "scripts" / "eval_deadline_tw.py"
)
_eval = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(_eval)

PAIRS = _eval.official_pairs()


@pytest.mark.parametrize("pair", PAIRS, ids=lambda p: f"{p['number']}-{p['event_date']}")
def test_the_engine_gives_the_official_last_day(pair):
    said = _eval.engine_says(pair)
    assert said == {"period_end": pair["period_end"], "last_day": pair["last_day"]}, pair["quotes"]


def test_the_file_is_what_it_says_it_is():
    assert Counter(p["how"] for p in PAIRS) == {"engine": 10, "arithmetic": 20, "period_end_only": 5}
    for p in PAIRS:
        assert p["quotes"] and p["url"].startswith("https://www.tipo.gov.tw/"), p["number"]
        assert ("months" in p) != ("days" in p)
        end = date.fromisoformat(p["period_end"])
        if p["last_day"] is None:
            assert p["how"] == "period_end_only" and p["note"]
        elif p["last_day"] != p["period_end"]:
            # Every move here is a weekend, so no holiday table is involved.
            assert p["moved_by"] == end.strftime("%A")
        else:
            assert end.weekday() < 5 or p["make_up_workday"] == p["period_end"]
