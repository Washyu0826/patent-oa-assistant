"""Check the TW deadline engine twice: against a second program written only from
the statute, and against last days computed by the authorities themselves.

1. Reconciliation. For every service date in the range, and for a letter that
   prints 2 months, one that prints 3 months and a refusal after re-examination
   (30 days, 訴願), compare

   * the product: ``backend.ai_engine.deadline.calculate_deadline``;
   * the check: ``statute_deadline`` / ``appeal_deadline`` below, which read like
     專利法 §20, 行政程序法 §48 and 訴願法 §14, 民法 §120 and §122, and share nothing
     with the product except the holiday table.

   Agreement shows that the arithmetic is implemented the way the text reads. It
   does NOT show that the text is read correctly (no patent attorney has reviewed
   the rules yet), or that the holiday table is right — both programs would then
   be wrong together.

2. Official last days (tests/data/official_deadlines_tw.json): 經濟部 appeal
   decisions, court judgments and TIPO's own worked examples. Somebody else's
   answers, so a misreading of ours would show here; but only for the kinds of
   period they happen to cover.

    python scripts/eval_deadline_tw.py --out tmp/evaluation

No model, no network. Exit code 1 if any date differs.
"""

from __future__ import annotations

import argparse
import calendar
import json
import sys
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

FIRST, LAST = date(2025, 1, 2), date(2026, 10, 31)
CALENDARS = ("2025.1", "2026.2", "2027.2")


def notice(months: int) -> str:
    """The sentence a TIPO notice prints its period in."""
    return f"請於文到次日起 {months} 個月內提出申復說明或修正。"


def period_end(service: date, months: int) -> date:
    """The day the months run out, before any rest day moves it."""
    first = service + timedelta(days=1)  # 專利法 §20: the day of service is not counted
    if first.day == 1:  # 行政程序法 §48-3: starts on the 1st -> whole calendar months
        idx = first.month - 1 + months - 1
        y, m = first.year + idx // 12, idx % 12 + 1
        return date(y, m, calendar.monthrange(y, m)[1])
    # §48-3: the day before the corresponding day, or that month's last day
    idx = first.month - 1 + months
    y, m = first.year + idx // 12, idx % 12 + 1
    last = calendar.monthrange(y, m)[1]
    return date(y, m, last) if first.day > last else date(y, m, first.day) - timedelta(days=1)


def statute_deadline(service: date, months: int, holidays: set[date]) -> date:
    """The last day to file, straight from the articles."""
    end = period_end(service, months)
    while end.weekday() >= 5 or end in holidays:  # §48-4: on to the next working day
        end += timedelta(days=1)
    return end


def appeal_deadline(service: date, holidays: set[date]) -> date:
    """訴願法 §14-1: within thirty days from the day after the decision arrived. §17
    leaves the counting to the Civil Code: the first day is not counted (民法 §120-2),
    a last day that is a rest day is replaced by the day after it (§122)."""
    day, counted = service, 0
    while counted < 30:
        day += timedelta(days=1)
        counted += 1
    while day.weekday() in (5, 6) or day in holidays:
        day += timedelta(days=1)
    return day


def engine_reply(service: date, text: str) -> dict:
    from backend.ai_engine.deadline import calculate_deadline

    mailed = datetime(service.year, service.month, service.day, 4, tzinfo=UTC)
    return calculate_deadline(mailed, "TW", service_date=service, oa_text=text, known_period_only=True)


def engine_deadline(service: date, text: str) -> date:
    return date.fromisoformat(engine_reply(service, text)["statutory_deadline"][:10])


def tw_holidays() -> set[date]:
    """The one thing both programs share."""
    from backend.ai_engine.deadline import get_holidays

    return set().union(*(get_holidays("TW", version) for version in CALENDARS))


# A refusal after re-examination that prints no period: the engine has to know the
# kind of letter to get this right.
SECOND_REFUSAL = "經濟部智慧財產局專利再審查核駁審定書 主文：本案應不予專利。"


def reconcile(months: int | None, first: date = FIRST, last: date = LAST) -> list[dict]:
    """One row per service date. ``months=None``: the 30 days of an appeal."""
    holidays = tw_holidays()
    text = notice(months) if months else SECOND_REFUSAL
    rows, day = [], first
    while day <= last:
        got = engine_deadline(day, text)
        want = statute_deadline(day, months, holidays) if months else appeal_deadline(day, holidays)
        rows.append(
            {
                "served": day.isoformat(),
                **({"months": months} if months else {"days": 30}),
                "engine": got.isoformat(),
                "statute": want.isoformat(),
            }
        )
        day += timedelta(days=1)
    return rows


# ---------------------------------------------------------------------------
# Last days computed by the authorities
# ---------------------------------------------------------------------------

OFFICIAL = ROOT / "tests" / "data" / "official_deadlines_tw.json"

# What the letter behind each pair printed (quoted in the decisions themselves).
_OFFICIAL_LETTER = {
    ("refusal served", 2, None): "專利核駁審定書 如不服本審定，得於審定書送達後2個月內，備具再審查理由書，向本局申請再審查。",
    ("refusal served", None, 60): "專利核駁審定書 如不服本審定，得於文到之次日起60日內，備具再審查理由書，向本局申請再審查。",
    ("allowance served", 3, None): "專利核准審定書 應於審定書送達後3個月內繳納證書費及第1年專利年費。",
}


def official_pairs() -> list[dict]:
    return json.loads(OFFICIAL.read_text(encoding="utf-8"))["pairs"]


def engine_says(pair: dict) -> dict:
    """The engine's ``period_end`` and ``last_day`` for one official pair."""
    from backend.ai_engine.deadline import _next_business_day, _period_end

    event = date.fromisoformat(pair["event_date"])
    months, days = pair.get("months"), pair.get("days")
    if pair["how"] == "engine":
        r = engine_reply(event, _OFFICIAL_LETTER[(pair["event"], months, days)])
        return {"period_end": r["period_last_day"], "last_day": r["statutory_deadline"][:10]}
    end = _period_end("TW", event, months, days)
    if pair["how"] == "period_end_only":  # the decision leaves the rest day open
        return {"period_end": end.isoformat(), "last_day": None}
    workdays = frozenset({date.fromisoformat(pair["make_up_workday"])} if "make_up_workday" in pair else ())
    return {"period_end": end.isoformat(), "last_day": _next_business_day(end, {}, workdays).isoformat()}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, default=ROOT / "data" / "eval")
    args = ap.parse_args()

    rows = [r for months in (2, 3, None) for r in reconcile(months)]
    late = [r for r in rows if r["engine"] > r["statute"]]
    early = [r for r in rows if r["engine"] < r["statute"]]
    official = official_pairs()
    off = [
        {**p, "engine": said}
        for p in official
        if (said := engine_says(p)) != {"period_end": p["period_end"], "last_day": p["last_day"]}
    ]
    summary = {
        "measured_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "service_dates": f"{FIRST} .. {LAST}",
        "service_date_count": (LAST - FIRST).days + 1,
        "periods_in_months": [2, 3],
        "periods_in_days": [30],
        "comparisons": len(rows),
        "equal": len(rows) - len(late) - len(early),
        "engine_later_than_statute": len(late),
        "engine_earlier_than_statute": len(early),
        "holiday_tables_shared_by_both": [f"TW_{v}" for v in CALENDARS],
        "official_last_days": len(official),
        "official_equal": len(official) - len(off),
        "official_served_letters": sum(p["how"] == "engine" for p in official),
        "official_sources": sorted({p["authority"] for p in official}),
        "rules_reviewed_by_a_patent_attorney": False,
    }
    args.out.mkdir(parents=True, exist_ok=True)
    out = args.out / "deadline_tw_reconciliation.json"
    out.write_text(
        json.dumps(
            {"summary": summary, "differences": late + early, "official_differences": off, "rows": rows},
            ensure_ascii=False,
            indent=1,
        ),
        encoding="utf-8",
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    print("written", out)
    return 1 if late or early or off else 0


if __name__ == "__main__":
    raise SystemExit(main())
