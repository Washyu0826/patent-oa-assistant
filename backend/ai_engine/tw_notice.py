"""What a letter from TIPO (智慧財產局) is, and which period it prints.

Rules only, no model, no dates. The deadline engine and the applicant view both
ask here, so the page can never call a letter one thing and compute it as
another.

The two refusals look alike and need different answers, which is where an
applicant without an attorney loses the case (經濟部 113 年經法字第 11317303760 號:
a second 再審查 request filed where only 訴願 was open, refused):

* 專利核駁審定書 (first instance)     -> 再審查, 2 months from service (專利法 §48)
* 專利再審查核駁審定書 (re-examination) -> 訴願, 30 days from service (訴願法 §14)
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Literal

NoticeKind = Literal["office_action", "rejection_decision", "reexam_decision", "unknown"]


@dataclass(frozen=True)
class Period:
    """Exactly one of the two is set."""

    months: int | None = None
    days: int | None = None


# The period the statute fixes for a letter of this kind. An office action has
# none: its period is set by the examiner and printed on the letter.
STATUTORY_PERIOD: dict[str, tuple[Period, str]] = {
    "rejection_decision": (Period(months=2), "Patent Act Art. 48"),
    "reexam_decision": (Period(days=30), "Administrative Appeal Act Art. 14"),
}

# How far down the title of a letter can be: a letterhead with address, contact
# and file number may come first.
_HEAD_CHARS = 600


_LOOKALIKES = str.maketrans("査内", "查內")


def squeeze(text: str | None) -> str:
    """Width-normalised and without any whitespace, so that spaces a PDF or a
    text recognition put between characters cannot hide a word. 査 and 内 are what
    text recognition often makes of 查 and 內."""
    return "".join(unicodedata.normalize("NFKC", text or "").split()).translate(_LOOKALIKES)


# Whichever title comes first is the letter's own; a later one is a reference
# (「本局前以審查意見通知函…」 inside a refusal, for example).
_TITLES: list[tuple[NoticeKind, re.Pattern[str]]] = [
    # The words 再審查 must belong to the title itself. A first refusal says
    # 「得申請再審查」 and 「備具再審查理由書」, neither of which matches.
    ("reexam_decision", re.compile(r"再審查(?:案件?)?之?(?:核駁|不予專利)之?審定書")),
    ("rejection_decision", re.compile(r"(?:核駁|不予專利)之?審定書")),
    ("office_action", re.compile(r"審查意見(?:最後)?通知|最後通知函")),
]
# What the letter calls itself. Every ruling of the office can be appealed (a utility
# model, an annuity, a request turned away); only a refusal is an 審定書.
_RULING_RE = re.compile(r"審定書|處分書")
# A plain 「函」 whose subject asks for a reply: 「主旨：檢送第…號專利申請案之審查意見，請於…內申復」.
_ASKS_FOR_A_REPLY_RE = re.compile(r"主旨:(?![^。]{0,200}(?:延期|展延|展期|延長))[^。]{0,160}?(?:審查意見|不[予准]專利)[^。]{0,80}?申復")
# The operative part of a refusal. An office action only threatens (「將不予專利」).
_REFUSED_RE = re.compile(r"應不予專利")


def _sentences(squeezed: str) -> list[str]:
    return re.split(r"[。；;]", squeezed)  # NFKC has turned ； into ;


def notice_type(text: str | None) -> NoticeKind:
    """Which kind of letter this is; ``unknown`` rather than a guess."""
    whole = squeeze(text)
    # What the letter itself says to do about it is the best evidence, and the only
    # one left when the text was pasted from the operative part on. 「本」 matters:
    # a second refusal recounts that the applicant 「不服初審核駁審定，申請再審查」.
    for remedy in (x for x in _sentences(whole) if "不服本" in x):
        if "再審查" in remedy:
            return "rejection_decision"
        if "訴願" in remedy:
            title = _RULING_RE.search(whole[:_HEAD_CHARS])
            refusal = "審定" in remedy or (title and title[0] == "審定書")
            return "reexam_decision" if refusal else "unknown"
    head = whole[:_HEAD_CHARS]
    refused = bool(_REFUSED_RE.search(whole))
    # 「再審查核駁審定書」 contains 「核駁審定書」 three characters later, so the earlier
    # start already prefers the longer title; n breaks no real tie.
    found = [
        (m.start(), n, kind)
        for n, (kind, rx) in enumerate(_TITLES)
        # A refusal cites the office action it follows; it is not one.
        if (m := rx.search(head)) and not (refused and kind == "office_action")
    ]
    if found:
        return min(found)[2]
    if refused and "審定書" in head:  # another wording of the title
        return "reexam_decision" if "再審查審定書" in head else "rejection_decision"
    return "office_action" if not refused and _ASKS_FOR_A_REPLY_RE.search(head) else "unknown"


# 「審查意見最後通知函」 as its own title, or 「本次通知為最後通知」. Not 「前次最後通知」, nor
# 「經最後通知者，…」, where a notice explains the rule.
_OWN_TITLE_RE = re.compile(r"審查意見(?P<final>最後)?通知|(?P<alone>最後通知)函")
_CALLS_ITSELF_FINAL_RE = re.compile(
    r"本(?:次|件|案|函)?(?:之)?(?:審查意見)?(?:通知)?函?(?<!並)(?:係|為|即為|屬)(?!非)[^。；;，,非未]{0,16}?最後通知(?!者)"
)


def is_final(text: str | None) -> bool:
    """An 審查意見最後通知: from now on the claims may only be changed in four ways (專利法 §43 IV),
    and a change of another kind does not count."""
    whole = squeeze(text)
    if notice_type(whole) != "office_action":
        return False
    title = _OWN_TITLE_RE.search(whole[:_HEAD_CHARS])
    return bool(title and (title["final"] or title["alone"]) or _CALLS_ITSELF_FINAL_RE.search(whole))


# ---------------------------------------------------------------------------
# The printed period
# ---------------------------------------------------------------------------

_CN_DIGIT = {"一": 1, "二": 2, "兩": 2, "两": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}
_NUMBER = r"(\d{1,3}|[一二兩两三四五六七八九十]{1,3})"
# Tied to service on purpose: 「文到（之）次日起」「送達（後）」「收到本通知函之次日起」. A letter that
# only says 「請於 7 日內繳納」 names no starting day, and nothing is counted from it.
_PERIOD_RE = re.compile(
    r"(?:(?:文到|送達|處分達到)[^。；;]{0,8}?(?:次日起|翌日起|後|起)|(?:收到|接到|接獲|收受)[^。；;，,]{0,14}?[次翌]日起)"
    r"[^。；;]{0,4}?" + _NUMBER + r"(個月|月|日|天)(?:以|之)?內"
)
# What the sentence that sets THIS letter's period talks about. A letter can print
# more than one period (「…2 個月內申復」 and 「…30 日內繳費」).
_ABOUT: dict[str, re.Pattern[str]] = {
    "office_action": re.compile(r"申復|修正|答辯"),
    "rejection_decision": re.compile(r"再審查"),
    "reexam_decision": re.compile(r"訴願"),
}
# TIPO warns of letters in its name that demand a transfer. Whatever else such a
# letter prints, no date is worked out from it.
_TRANSFER_RE = re.compile(r"匯款|匯入|轉帳|ATM", re.I)

MAX_MONTHS = 6
MAX_DAYS = 120


def _number(token: str) -> int | None:
    if token.isdigit():
        return int(token)
    if "十" in token:
        tens, _, ones = token.partition("十")
        if len(tens) > 1 or len(ones) > 1:
            return None
        return _CN_DIGIT.get(tens, 1) * 10 + _CN_DIGIT.get(ones, 0)
    return _CN_DIGIT.get(token) if len(token) == 1 else None


def printed_period(text: str | None, kind: str | None = None) -> Period | None:
    """The period printed on the letter, or None.

    Implausible values (0, 13 months, 900 days) are misreads and count as not
    printed. ``kind``: which letter this is, when the caller already knows."""
    whole = squeeze(text)
    if not whole:
        return None
    kind = kind or notice_type(whole)
    about = _ABOUT.get(kind)
    own: list[Period] = []  # said about this letter's own remedy
    other: list[Period] = []
    for sentence in _sentences(whole):
        if _TRANSFER_RE.search(sentence):
            continue
        for m in _PERIOD_RE.finditer(sentence):
            n = _number(m.group(1)) or 0
            months = m.group(2) in ("個月", "月")
            if not 0 < n <= (MAX_MONTHS if months else MAX_DAYS):
                continue
            period = Period(months=n) if months else Period(days=n)
            (own if about and about.search(sentence) else other).append(period)
    if own:
        return own[0]
    # A refusal has its period by statute; a period it prints for something else
    # (paying a fee, inspecting the file) is not the answer.
    return other[0] if other and kind not in STATUTORY_PERIOD else None


def period_for(text: str | None, kind: str | None = None) -> tuple[Period | None, str]:
    """``(period, basis)``: printed on the letter (basis ``"notice"``), else fixed
    by statute for its kind (the article), else ``(None, "")``."""
    kind = kind or notice_type(text)
    if printed := printed_period(text, kind):
        return printed, "notice"
    if kind in STATUTORY_PERIOD:
        return STATUTORY_PERIOD[kind]
    return None, ""
