"""OA mailing/issue-date extraction (the start event of every statutory
deadline). A wrong pick — today's date, or the application's filing date —
silently shifts the deadline, so the label-first rules are pinned here."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from backend.ai_engine.oa_analyzer import extract_received_date

SAMPLES = Path(__file__).resolve().parents[2] / "data" / "oa_samples"


@pytest.mark.parametrize(
    "fname,expected",
    [
        ("sample_oa_tw.txt", date(2025, 8, 18)),  # 發文日期：中華民國 114 年 8 月 18 日
        ("sample_oa_us.txt", date(2025, 4, 15)),  # Mailing Date: 2025-04-15
        ("sample_oa_cn.txt", date(2025, 4, 15)),  # 发文日：2025年04月15日
        ("sample_oa_kr.txt", date(2025, 4, 15)),  # 발송일: 2025년 04월 15일
        ("sample_oa_ep.txt", date(2025, 4, 15)),  # Date of this communication: 2025-04-15
    ],
)
def test_shipped_samples(fname, expected):
    got = extract_received_date((SAMPLES / fname).read_text(encoding="utf-8"))
    assert got is not None and got.date() == expected


@pytest.mark.parametrize(
    "text,expected",
    [
        # TW: a filing date (申請日) appearing first must NOT be picked.
        ("申請日為 113 年 9 月 12 日。\n發文日期：中華民國 114 年 5 月 29 日", date(2025, 5, 29)),
        ("申請日：民國113年9月12日　本局中華民國114年5月29日函", date(2025, 5, 29)),
        # US variants
        ("Filing Date: 2024-01-02\nDate mailed: 04/15/2025", date(2025, 4, 15)),
        ("Notification Date: April 15, 2025", date(2025, 4, 15)),
        ("Filing Date: 01/02/2024\nNotification Date: 2025/04/15", date(2025, 4, 15)),
        # CN / KR labelled
        ("申请日：2024年01月02日\n发文日：2025年04月15日", date(2025, 4, 15)),
        ("출원일: 2024년 01월 02일\n발송일: 2025년 04월 15일", date(2025, 4, 15)),
        # Unlabelled fallback: first non-filing date
        ("Ref x — 2025-03-01 — see attached", date(2025, 3, 1)),
    ],
)
def test_label_first_and_never_filing_date(text, expected):
    got = extract_received_date(text)
    assert got is not None and got.date() == expected


@pytest.mark.parametrize(
    "text", ["", "no dates here", "Filed 2024-01-02 only", "申請日：2024年01月02日"]
)
def test_returns_none_rather_than_a_filing_date(text):
    assert extract_received_date(text) is None


@pytest.mark.parametrize(
    ("text", "labelled"),
    [
        ("發文日期：中華民國 115 年 12 月 7 日", date(2026, 12, 7)),
        ("引證一於 2019 年 5 月 12 日公開", None),  # a date, but not the letter's own
        ("", None),
    ],
)
def test_labelled_only_takes_no_guess(text, labelled):
    got = extract_received_date(text, labelled_only=True)
    assert (got.date() if got else None) == labelled


def test_the_document_says_whether_its_date_was_read():
    """Nothing may be counted from the fallback (the time of analysis)."""
    from backend.ai_engine.oa_analyzer import make_oa_document

    def doc(text, **kw):
        return make_oa_document("tenant_a", "CASE-1", "TW1", text, [], **kw)

    assert doc("發文日期：中華民國 115 年 12 月 7 日").received_date_found is True
    assert doc("審查意見通知函").received_date_found is False
    guess = "引證一於 2019 年 5 月 12 日公開"
    assert doc(guess).received_date_found is True  # the attorney view keeps the guess
    assert doc(guess, labelled_date_only=True).received_date_found is False
