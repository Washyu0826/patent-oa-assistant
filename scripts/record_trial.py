"""Records what the web trial plays back (frontend/src/trial/recordings).

The trial is the product's own page without a server behind it. What the server would
answer is recorded here and not touched afterwards:

* every line of the live reply to a sample letter, with the second it came in, from a
  running gateway with a real model behind it;
* what the same model says, reading once more, to the one sentence a visitor can try that
  no rule stops (``meaning`` in tricks.json: every fact right, the meaning wrong);
* the last day for a reply, for every day a sample can have been served on, from the
  deadline engine. A visitor sees the letter as if it had just arrived, whenever they come.

The second reading is asked for directly, so the model settings of the running engine have
to be in this program's environment too:

    LLM_MODE=local LLM_MODEL_LOCAL=gemma4:12b-it-qat \\
        python scripts/record_trial.py --gateway http://127.0.0.1:8010 --machine "RTX 3060 12 GB"
    python scripts/record_trial.py --deadlines-only
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from datetime import date, datetime, timedelta
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import scripts.recorded_model  # noqa: E402, F401  (secrets for the settings; nothing is kept)

# isort: split

from backend.ai_engine import deadline, explain, notice_text  # noqa: E402

SAMPLES = ROOT / "frontend/src/lib/letterSample.js"
OUT = ROOT / "frontend/src/trial/recordings"
TRICKS = ROOT / "frontend/src/trial/tricks.json"
FIRST_DAY = date(2026, 12, 1)


def sample(name: str) -> str:
    """The letter as it stands in the page's own source."""
    return re.search(rf"\b{name} = `(.*?)`", SAMPLES.read_text(encoding="utf-8"), re.S)[1]


def printed_dates() -> str:
    return re.search(r"SAMPLE_SERVICE_DATE = '([\d-]+)'", SAMPLES.read_text(encoding="utf-8"))[1]


def write(name: str, content: object, **how) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / f"{name}.json"
    path.write_text(json.dumps(content, ensure_ascii=False, **how) + "\n", encoding="utf-8", newline="\n")
    print(f"{path.relative_to(ROOT)}: {path.stat().st_size / 1024:.0f} KB")


def deadlines() -> None:
    """``{day served: [last day to reply, reminder a week before, day the period ends, rest
    days in between]}`` for letters that give two months, as both samples do, as far as
    the calendars reach."""
    texts = [sample("SAMPLE_NOTICE"), sample("LONG_SAMPLE_NOTICE")]
    found: dict[str, list] = {}
    day = FIRST_DAY
    while True:
        issued = datetime.combine(day, datetime.min.time(), tzinfo=deadline.ZoneInfo("Asia/Taipei"))
        try:
            a, b = (deadline.calculate_deadline_strict(issued, "TW", service_date=day, oa_text=text) for text in texts)
        except deadline.CalendarRangeError:
            break
        if a != b or a["period_months"] != 2:
            sys.exit("the two samples no longer give the same period")
        rest = [[r["date"], r["name"]] for r in a["rest_days_skipped"]]
        last, reminder = (a[key][:10] for key in ("statutory_deadline", "recommended_internal_deadline"))
        found[day.isoformat()] = [last, reminder, a["period_last_day"], rest]
        day += timedelta(days=1)
    write("deadlines", {"served": found}, separators=(",", ":"))


def second_reading(name: str, text: str, quote: str) -> dict:
    """What the model says to the sentence with the right facts and the wrong meaning, held
    against the paragraph the first sentence of the answer rests on, as on the page."""
    plain = json.loads(TRICKS.read_text(encoding="utf-8"))["meaning"]
    index = notice_text.NoticeIndex(text)
    parts = [part for o in notice_text.objections_in(text) for part in o.parts]
    part = next(p for p in parts if index.locate(quote, p.span))
    verdict, _usage = explain.second_reading(part.text, plain)
    if verdict not in explain.SECOND_READER_REMOVES:
        sys.exit(f"{name}: read once more, the model lets the wrong meaning pass ({verdict})")
    return {"plain": plain, "reason": explain.SECOND_READER_REMOVES[verdict]}


def reply(gateway: str, name: str, text: str, machine: str) -> None:
    """One letter, read by the running service as any other."""
    with httpx.Client(base_url=gateway, timeout=600) as client:
        guest = client.post("/v1/auth/guest").raise_for_status().json()
        body = {
            "oa_text": text,
            "case_id": "CASE-MY-001",
            "target_patent_no": f"TW{re.search(r'第 (\d+) 號', text)[1]}",
            "audience": "inventor",
            "service_date": printed_dates(),
        }
        headers = {"Authorization": f"Bearer {guest['token']}", "X-Case-Id": body["case_id"]}
        lines = []
        started = time.monotonic()
        with client.stream("POST", "/v1/oa/explain", json=body, headers=headers) as response:
            response.raise_for_status()
            for line in response.iter_lines():
                lines.append([round(time.monotonic() - started, 2), json.loads(line)])
    if lines[-1][1] != {"done": True}:
        sys.exit(f"{name}: the reply broke off: {lines[-1][1]}")
    said = lines[-2][1]["plain_explanation"]
    if said["unanswered"]:
        sys.exit(f"{name}: the model left {said['unanswered']} objections without an answer")
    recorded = {
        "on": date.today().isoformat(),
        "model": said["model_used"],
        "machine": machine,
        "seconds": lines[-1][0],
        "second_reading": second_reading(name, text, said["issues"][0]["quote"]),
    }
    print(f"{name}: {len(lines)} lines in {lines[-1][0]} s by {said['model_used']}")
    write(name, {"recorded": recorded, "lines": lines}, separators=(",", ":"))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--gateway", default="http://127.0.0.1:8010")
    ap.add_argument("--machine", default="", help="what it ran on, as the page will say it")
    ap.add_argument("--deadlines-only", action="store_true")
    args = ap.parse_args()
    deadlines()
    if not args.deadlines_only:
        reply(args.gateway, "short", sample("SAMPLE_NOTICE"), args.machine)
        reply(args.gateway, "long", sample("LONG_SAMPLE_NOTICE"), args.machine)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
