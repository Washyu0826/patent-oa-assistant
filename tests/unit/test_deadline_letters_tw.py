"""Which letter from TIPO is this, which period does it give, and what is the day
nobody can be late on (backend/ai_engine/tw_notice.py + deadline.py).

The mistake these tests exist for is a real one: a refusal after re-examination
treated like a first refusal. The remedy is then the wrong one and the date a
month too late.
"""

from __future__ import annotations

import time
from datetime import UTC, date, datetime

import pytest

from backend.ai_engine import notice_text
from backend.ai_engine.deadline import calculate_deadline
from backend.ai_engine.tw_notice import Period, is_final, notice_type, printed_period
from backend.shared.models import DeadlineInfo

LETTERHEAD = "經濟部智慧財產局\n{title}\n\n機關地址：臺北市大安區辛亥路 2 段 185 號 3 樓\n受文者：林大川 君\n發文日期：中華民國 115 年 12 月 1 日\n\n"
FIRST = LETTERHEAD.format(title="專利核駁審定書") + (
    "主文：本案應不予專利。\n理由：本局前以審查意見通知函請申請人申復。請求項 1 不具進步性。\n"
    "如不服本審定，得於審定書送達後2個月內，備具再審查理由書一式2份及規費新臺幣7,000元整，向本局申請再審查。"
)
SECOND = LETTERHEAD.format(title="專利再審查核駁審定書") + (
    "主文：本案應不予專利。\n理由：申請人不服初審核駁審定，申請再審查。請求項 1 不具進步性。\n"
    "如不服本審定，得於文到之次日起30日內，備具訴願書正、副本，經由本局向經濟部提起訴願。"
)
OFFICE_ACTION = LETTERHEAD.format(title="審查意見通知函") + (
    "主旨：第 115999042 號專利申請案經審查有說明一所述情事，請於文到次日起 2 個月內提出申復說明或修正。"
    "屆期未申復說明或修正者，依專利法第46條第2項規定將不予專利，請查照。"
)


def _calc(text, *, issued=(2026, 12, 1), served=date(2026, 12, 3), known_period_only=True):
    received = datetime(*issued, 4, tzinfo=UTC) if issued else None
    r = calculate_deadline(received, "TW", service_date=served, oa_text=text, known_period_only=known_period_only)
    DeadlineInfo(**r)  # fits the wire model
    return r


# --------------------------------------------------------------------------- #
# Which letter
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    ("title", "kind"),
    [
        ("審查意見通知函", "office_action"),
        ("專利審查意見通知函", "office_action"),
        ("審查意見最後通知函", "office_action"),
        ("專利核駁審定書", "rejection_decision"),
        ("發明專利核駁審定書", "rejection_decision"),
        ("專利再審查核駁審定書", "reexam_decision"),
        ("發明專利再審查核駁審定書", "reexam_decision"),
        ("專利再審查案核駁審定書", "reexam_decision"),
        ("設計專利再審查不予專利審定書", "reexam_decision"),
        ("專 利 再 審 查 核 駁 審 定 書", "reexam_decision"),  # PDF / text recognition
        ("專 利 再 審 査 核 駁 審 定 書", "reexam_decision"),  # 査 read for 查
        ("專 利 核 駁 審 定 書", "rejection_decision"),
        ("專利再審查核准審定書", "unknown"),
        ("專利核准審定書", "unknown"),
        ("專利年費催繳通知", "unknown"),
    ],
)
def test_title(title, kind):
    assert notice_type(LETTERHEAD.format(title=title)) == kind


@pytest.mark.parametrize(
    ("title", "said", "final"),
    [
        ("審查意見最後通知函", "", True),
        ("專 利 審 查 意 見 最 後 通 知 函", "", True),  # PDF / text recognition
        ("最後通知函", "", True),
        ("審查意見通知函", "說明：一、本次通知為最後通知。", True),
        ("審查意見通知函", "說明：一、本函係專利法第43條第4項所稱之最後通知。", True),
        ("審查意見通知函", "", False),
        ("審查意見通知函", "說明：一、本次通知非屬最後通知。", False),
        ("審查意見通知函", "說明：一、本通知並非最後通知。", False),
        ("審查意見通知函", "說明：一、前次最後通知有所不當，本次重新發給審查意見通知。", False),
        ("審查意見通知函", "說明：一、本案前已發給最後通知，惟該通知未指出請求項 3。", False),
        ("審查意見通知函", "說明：一、經最後通知者，申請專利範圍之修正僅得就下列事項為之。", False),
        ("專利核駁審定書", "理由：本局前以審查意見最後通知函通知申請人。", False),
    ],
)
def test_final_notice(title, said, final):
    """After an 審查意見最後通知 only four kinds of change to the claims count; the page must
    say so, and must not say so about a notice that only mentions one."""
    assert is_final(LETTERHEAD.format(title=title) + said) is final


def test_a_first_refusal_that_mentions_re_examination_is_still_a_first_refusal():
    assert notice_type(FIRST) == "rejection_decision"
    assert notice_type("專利核駁審定書\n本案得申請再審查。備具再審查理由書。") == "rejection_decision"


def test_a_later_title_is_only_a_reference():
    assert "審查意見通知函" in FIRST and notice_type(FIRST) == "rejection_decision"
    assert notice_type("審查意見通知函\n貴公司所稱之專利核駁審定書…") == "office_action"


@pytest.mark.parametrize("letter", [FIRST, SECOND])
def test_without_a_title_the_remedy_sentence_decides(letter):
    """Pasted from the operative part on. 「申請再審查」 in the history of a second
    refusal must not turn it into a first one."""
    assert notice_type(letter[letter.index("主文") :]) == notice_type(letter)


@pytest.mark.parametrize(
    "letter",
    [
        "新型專利舉發案處分書\n主文：舉發成立，應撤銷專利權。\n如不服本處分，得於送達之次日起30日內提起訴願。",
        "再審查案不受理處分書\n說明：前經本局以核駁審定書審定不予專利。\n如不服本處分，得於送達之次日起30日內提起訴願。",
        "如不服本處分，得於送達之次日起30日內，備具訴願書，經由本局向經濟部提起訴願。",
    ],
)
def test_what_can_be_appealed_is_not_always_a_refusal(letter):
    """The printed 30 days still count; only the name of the letter is left open."""
    assert notice_type(letter) == "unknown"
    assert printed_period(letter) == Period(days=30)


@pytest.mark.parametrize(
    ("subject", "kind"),
    [
        ("檢送第115999043號發明專利申請案之審查意見，請於文到次日起3個月內申復，請查照。", "office_action"),
        ("第115999043號專利申請案經審查尚有不予專利之事由，請於文到次日起2個月內提出申復或修正。", "office_action"),
        ("貴公司就第115999043號申請案之審查意見申請延期申復一案，准予展延2個月。", "unknown"),
        ("請於文到次日起30日內繳納第115999043號專利申請案之申請費。", "unknown"),
    ],
)
def test_a_plain_letter_is_what_its_subject_asks_for(subject, kind):
    """The title is only 「函」."""
    assert notice_type(f"經濟部智慧財產局　函\n受文者：○○公司\n主旨：{subject}\n說明：\n一、略。") == kind


@pytest.mark.parametrize("text", ["", None, "您好", "請於 7 日內繳納新臺幣 5,000 元", "屆期未申復者將不予專利"])
def test_unknown_rather_than_a_guess(text):
    assert notice_type(text) == "unknown"


# --------------------------------------------------------------------------- #
# The printed period
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    ("text", "period"),
    [
        ("請於文到次日起 2 個月內提出申復說明或修正", Period(months=2)),
        ("請於收到本通知函之次日起三個月內，以書面提出申復或修正", Period(months=3)),
        ("請於接獲本審查意見通知函次日起2個月內提出申復", Period(months=2)),
        ("申請人於收到前次通知函後，已於 3 個月內提出申復", None),  # what the applicant did
        ("請於文到之次日起２個月內", Period(months=2)),
        ("得於審定書送達後二個月內備具理由書，申請再審查", Period(months=2)),
        ("得於文到之次日起30日內提起訴願", Period(days=30)),
        ("得於送達之次日起三十日內提起訴願", Period(days=30)),
        ("得於文到次日起三十天內", Period(days=30)),
        ("應自行政處分達到或公告期滿之次日起三十日內為之", Period(days=30)),
        ("得於文到之次日起60日內，備具再審查理由書", Period(days=60)),  # letters before 2013
        ("請 於 文 到 次 日 起 １ ４ 日 內 補 正", Period(days=14)),
        ("請於文到次\n日起 2 個月內", Period(months=2)),
        ("請於文到次日起四十五日以內", Period(days=45)),
        ("請於 7 日內繳納", None),  # from which day?
        ("請於文到次日起 13 個月內", None),
        ("請於文到次日起 0 日內", None),
        ("請於文到次日起 900 日內", None),
        ("請於文到次日起 30 個工作天內", None),
        ("請於文到次日起 7 日內匯款 68,000 元至指定帳戶", None),
        ("本案申請日為113年3月14日", None),
        ("", None),
        (None, None),
    ],
)
def test_printed_period(text, period):
    assert printed_period(text) == period


def test_the_period_is_the_one_for_this_letters_own_remedy():
    fee_first = OFFICE_ACTION.replace("主旨：", "主旨：請於文到次日起 30 日內補繳規費；")
    assert printed_period(fee_first) == Period(months=2)
    assert "申復" in notice_text.period_quote(fee_first)
    # A refusal has its period by statute; one it prints for a fee is not it.
    assert _calc(FIRST.split("如不服")[0] + "請於文到次日起 10 日內補繳規費。")["period_months"] == 2


def test_the_quote_is_the_sentence_that_prints_the_days():
    assert notice_text.period_quote(SECOND).startswith("如不服本審定，得於文到之次日起30日內")
    assert notice_text.period_quote("經濟部智慧財產局\n請於 7 日內繳納新臺幣 5,000 元。") is None


def test_hostile_text_does_not_hang_the_reader():
    started = time.monotonic()
    for junk in ("文到" * 40_000, "不服" * 40_000, "送達次日起" * 20_000, "再審查" * 40_000 + "應不予專利"):
        notice_type(junk)
        printed_period(junk)
    assert time.monotonic() - started < 3


# --------------------------------------------------------------------------- #
# The date
# --------------------------------------------------------------------------- #


def test_a_refusal_after_re_examination_has_thirty_days_not_two_months():
    r = _calc(SECOND)
    # 3 December + 30 days = Saturday 2 January, so Monday the 4th.
    assert r["statutory_deadline"][:10] == "2027-01-04"
    assert (r["period_months"], r["period_days"]) == (None, 30)
    assert r["period_applied"] == "30 days (stated in the notice)"
    assert any("postmark does not count" in a for a in r["assumptions"])


@pytest.mark.parametrize(
    ("letter", "label", "months", "days"),
    [
        (FIRST, "2 months (Patent Act Art. 48)", 2, None),
        (SECOND, "30 days (Administrative Appeal Act Art. 14)", None, 30),
    ],
)
def test_a_refusal_that_prints_no_period_takes_the_statutory_one(letter, label, months, days):
    r = _calc(letter.split("如不服")[0])
    assert (r["period_applied"], r["period_months"], r["period_days"]) == (label, months, days)


@pytest.mark.parametrize(
    "letter",
    [
        LETTERHEAD.format(title="專利年費催繳通知") + "請於 7 日內繳納新臺幣 5,000 元，逾期專利權消滅。",
        LETTERHEAD.format(title="重要通知") + "請於文到次日起 7 日內匯款新臺幣 68,000 元。",
        LETTERHEAD.format(title="審查意見通知函") + "請儘速提出申復。",
        "",
    ],
)
def test_an_applicant_gets_no_date_from_a_letter_we_cannot_read(letter):
    r = _calc(letter)
    assert r["statutory_deadline"] is None and r["recommended_internal_deadline"] is None
    assert r["no_deadline_reason"] == "unknown_period" and r["safe_deadline"] is None
    assert (r["period_months"], r["period_days"], r["period_applied"]) == (None, None, None)


def test_the_attorney_view_keeps_the_conservative_assumption():
    r = _calc(LETTERHEAD.format(title="審查意見通知函"), known_period_only=False)
    assert (r["period_applied"], r["period_months"]) == ("2 months", 2)
    assert r["no_deadline_reason"] is None


def test_an_unknown_letter_that_prints_its_period_is_computed():
    r = _calc(LETTERHEAD.format(title="補正通知") + "請於文到次日起 1 個月內補正委任書。")
    assert r["statutory_deadline"][:10] == "2027-01-04"  # 3 January is a Sunday
    assert r["period_months"] == 1


def test_no_start_date_has_its_own_reason():
    r = _calc(FIRST, issued=None, served=None)
    assert r["statutory_deadline"] is None and r["no_deadline_reason"] == "no_start_date"


@pytest.mark.parametrize("jurisdiction", ["US", "JP", "EP", "CN", "KR"])
def test_the_period_is_a_number_everywhere(jurisdiction):
    r = calculate_deadline(datetime(2026, 3, 2, 4, tzinfo=UTC), jurisdiction)
    assert (r["period_months"] is None) != (r["period_days"] is None)
    assert r["period_applied"].startswith(str(r["period_months"] or r["period_days"]))


def test_a_period_that_ends_on_a_saturday_says_monday_morning():
    """行政程序法 §48-4; also 智慧財產法院 105 年度行專訴字第 94 號. Appeals follow the
    Civil Code, which has no such half day."""
    saturday = _calc(OFFICE_ACTION, issued=(2026, 3, 9), served=date(2026, 3, 9))
    assert saturday["period_last_day"] == "2026-05-09" and saturday["statutory_deadline"][:10] == "2026-05-11"
    assert any("Monday MORNING" in w for w in saturday["warnings"])
    assert not any("Monday MORNING" in w for w in _calc(SECOND)["warnings"])


# --------------------------------------------------------------------------- #
# The day nobody is late on
# --------------------------------------------------------------------------- #


def test_the_opening_story():
    """經訴字第 10806306750 號: he read the postmark as the 19th and was a day late.
    With his wrong date the computed deadline is a day late too; the day counted
    from the letter's own date is the one the ministry said was the last."""
    r = _calc(FIRST, issued=(2019, 1, 17), served=date(2019, 1, 19))
    assert r["statutory_deadline"][:10] == "2019-03-19"
    assert r["safe_deadline"] == "2019-03-18"


def test_no_second_date_when_it_adds_nothing():
    # 17 March 2019 is a Sunday, so both ways lead to the 18th.
    assert _calc(FIRST, issued=(2019, 1, 17), served=date(2019, 1, 18))["safe_deadline"] is None
    # Already counted from the issue date.
    assert _calc(FIRST, served=None)["safe_deadline"] is None
    # No issue date on the letter: nothing to count from.
    assert _calc(FIRST, issued=None)["safe_deadline"] is None


@pytest.mark.parametrize("letter", [OFFICE_ACTION, FIRST, SECOND])
@pytest.mark.parametrize("gap", [1, 2, 9, 30])
def test_the_safe_day_is_never_later(letter, gap):
    for month in range(1, 13):
        issued = date(2025, month, 27)
        served = date.fromordinal(issued.toordinal() + gap)
        r = _calc(letter, issued=(issued.year, issued.month, issued.day), served=served)
        assert r["safe_deadline"] is None or r["safe_deadline"] < r["statutory_deadline"][:10]
