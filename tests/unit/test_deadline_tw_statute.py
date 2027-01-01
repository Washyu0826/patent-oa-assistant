"""TW period arithmetic (專利法 §20, 行政程序法 §48, 訴願法 §14) and the period
printed on a notice. Which letter it is: test_deadline_letters_tw.py. Dates worked
out by the authorities: test_deadline_official_tw.py.

The oracle behind ``test_every_service_date_matches_the_statute`` lives in
scripts/eval_deadline_tw.py: written from the statute, not from the engine, and
sharing only the holiday table with it.
"""

from __future__ import annotations

import importlib.util
from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from backend.ai_engine.deadline import (
    add_months_after_event,
    calculate_deadline,
    detect_tw_stated_months,
)
from backend.shared.models import DeadlineInfo

_SPEC = importlib.util.spec_from_file_location(
    "eval_deadline_tw", Path(__file__).resolve().parents[2] / "scripts" / "eval_deadline_tw.py"
)
_eval = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(_eval)
reconcile = _eval.reconcile


@pytest.mark.parametrize(
    ("served", "months", "last_day"),
    [
        # Starts on the 1st of a month -> runs to the END of the last month.
        (date(2025, 2, 28), 2, date(2025, 4, 30)),
        (date(2025, 6, 30), 2, date(2025, 8, 31)),
        (date(2025, 11, 30), 2, date(2026, 1, 31)),
        (date(2025, 4, 30), 3, date(2025, 7, 31)),
        # No corresponding day in the last month -> that month's last day.
        (date(2025, 12, 29), 2, date(2026, 2, 28)),
        (date(2025, 12, 30), 2, date(2026, 2, 28)),
        # The ordinary case: the day before the corresponding day.
        (date(2025, 6, 15), 2, date(2025, 8, 15)),
        (date(2025, 1, 31), 2, date(2025, 3, 31)),
        (date(2025, 12, 31), 2, date(2026, 2, 28)),
    ],
)
def test_months_after_event(served, months, last_day):
    assert add_months_after_event(served, months) == last_day


@pytest.mark.parametrize("months", [2, 3, None], ids=["2 months", "3 months", "30 days"])
def test_every_service_date_matches_the_statute(months):
    rows = reconcile(months)
    assert len(rows) == 668
    assert [r for r in rows if r["engine"] != r["statute"]] == []


@pytest.mark.parametrize(
    ("text", "months"),
    [
        ("請於文到次日起 2 個月內提出申復說明或修正", 2),
        ("請於文到次日起三個月內提出", 3),
        ("請於文到之次日起２個月內", 2),
        ("得於審定書送達後二個月內備具理由書，申請再審查", 2),
        ("本案申請日為113年3月14日", None),
        ("文到次日起 30 日內", None),
        ("", None),
        (None, None),
    ],
)
def test_period_printed_on_the_notice(text, months):
    assert detect_tw_stated_months(text) == months


def test_printed_period_wins_and_is_named():
    r = calculate_deadline(
        datetime(2026, 3, 2, 4, tzinfo=UTC), "TW", oa_text="請於文到次日起 3 個月內提出申復說明"
    )
    assert r["period_applied"] == "3 months (stated in the notice)"
    # Nothing to assume about domicile when the notice says it outright.
    assert not any("conservative" in a for a in r["assumptions"])


def test_no_printed_period_stays_at_two_months_with_the_note():
    r = calculate_deadline(datetime(2026, 3, 2, 4, tzinfo=UTC), "TW", oa_text="審查意見通知函")
    assert r["period_applied"] == "2 months"
    assert any("conservative" in a for a in r["assumptions"])


# ---------- no issue date on the notice ----------
# Found with a PDF whose digits came out as "1 1 4 年": the issue date was
# unreadable, "today" stood in for it, and the applicant's own service date was
# then discarded for being earlier than "today". The deadline came out 12 days
# too late.


def test_the_applicants_service_date_is_enough():
    r = calculate_deadline(None, "TW", service_date=date(2026, 12, 9), oa_text="請於文到次日起 2 個月內提出")
    assert r["statutory_deadline"][:10] == "2027-02-11"
    assert (r["start_date"], r["start_date_basis"]) == ("2026-12-09", "service_date")
    assert r["mailing_date"] is None  # not invented


@pytest.mark.parametrize(
    ("jurisdiction", "service"),
    [("TW", None), ("CN", None), ("US", None), ("US", date(2026, 12, 9)), ("XX", None)],
)
def test_nothing_to_count_from_gives_no_date(jurisdiction, service):
    """US periods run from mailing, so a service date does not help there."""
    r = calculate_deadline(None, jurisdiction, service_date=service)
    assert r["statutory_deadline"] is None and r["recommended_internal_deadline"] is None
    assert r["days_remaining"] is None and r["start_date_basis"] == "unknown"
    assert "NOT computed" in r["warnings"][0]
    assert DeadlineInfo(**r).statutory_deadline is None  # fits the wire model
