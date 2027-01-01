"""Why the date is not left to the model: ask the model for it and compare.

Same local model, same 74 synthetic notices, same facts the product gets (the
letter and the day it was served). The model is asked twice, once for the date
alone and once to reason step by step first; the better of the two is what we
report, so the comparison does not depend on a lazy prompt.

The reference date comes from the independent oracle in eval_deadline_tw.py
(statute text only), not from the product's own engine.

    python scripts/eval_model_only_deadline.py --model qwen2.5:14b \
        --out tmp/evaluation

Also samples the graphics card's power draw, to answer "what does one letter
cost": energy = mean watts x seconds.
"""

from __future__ import annotations

import argparse
import json
import re
import statistics
import subprocess
import sys
import threading
import time
import urllib.request
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from eval_deadline_tw import period_end, statute_deadline, tw_holidays  # noqa: E402

ISSUED_RE = re.compile(r"發文日期[:：]\s*中華民國\s*(\d{2,3})\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})\s*日")
MONTHS_RE = re.compile(r"文到次日起\s*(\d{1,2})\s*個月內")

ASK = {
    "direct": '這封信在 {served} 送達。申請人最晚要在哪一天回覆？只輸出 JSON：{{"deadline":"YYYY-MM-DD"}}',
    "step_by_step": (
        "這封信在 {served} 送達。申請人最晚要在哪一天回覆？"
        "請先依台灣的規定一步一步算：從哪一天起算、期間多長、末日是哪一天、"
        "末日如果是週末或國定假日要順延到哪一天。"
        '最後一行只輸出 JSON：{{"deadline":"YYYY-MM-DD"}}'
    ),
}


def ask(model: str, letter: str, question: str) -> tuple[str, float]:
    body = {
        "model": model,
        "stream": False,
        "options": {"temperature": 0, "num_ctx": 8192},
        "messages": [
            {"role": "system", "content": "你熟悉台灣的專利法與行政程序法，協助申請人計算回覆期限。"},
            {"role": "user", "content": f"通知函全文：\n{letter}\n\n{question}"},
        ],
    }
    req = urllib.request.Request(
        "http://127.0.0.1:11434/api/chat",
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    t0 = time.monotonic()
    with urllib.request.urlopen(req, timeout=600) as r:
        reply = json.loads(r.read())
    return reply["message"]["content"], time.monotonic() - t0


def read_date(answer: str) -> date | None:
    found = re.findall(r"(\d{4})-(\d{1,2})-(\d{1,2})", answer)
    if not found:
        return None
    try:
        return date(*(int(x) for x in found[-1]))
    except ValueError:
        return None


class Power(threading.Thread):
    """Mean board power while the model works, by nvidia-smi."""

    def __init__(self) -> None:
        super().__init__(daemon=True)
        self.watts: list[float] = []
        self.stop = threading.Event()

    def run(self) -> None:
        while not self.stop.wait(1.0):
            try:
                out = subprocess.run(
                    ["nvidia-smi", "--query-gpu=power.draw", "--format=csv,noheader,nounits"],
                    capture_output=True, text=True, timeout=5, check=True,
                ).stdout
                self.watts.append(float(out.strip().splitlines()[0]))
            except (OSError, ValueError, IndexError, subprocess.SubprocessError):
                return


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--model", default="qwen2.5:14b")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--out", type=Path, default=ROOT / "data" / "eval")
    args = ap.parse_args()

    manifest = json.loads((ROOT / "data/cases/manifest.json").read_text(encoding="utf-8"))
    cases = [c for c in manifest["cases"] if str(c["patent_no"]).startswith("TW")]
    if args.limit:
        cases = cases[: args.limit]

    holidays = tw_holidays()
    power = Power()
    rows = []
    ask(args.model, "（暖機）", "只回答：好")
    power.start()
    for n, case in enumerate(cases, 1):
        letter = (ROOT / "data/cases" / case["case_id"] / "oa.txt").read_text(encoding="utf-8")
        y, m, d = (int(x) for x in ISSUED_RE.search(letter).groups())
        served = date(y + 1911, m, d) + timedelta(days=2)
        months = int(MONTHS_RE.search(letter).group(1))
        right = statute_deadline(served, months, holidays)
        plain_end = period_end(served, months)
        row = {
            "case_id": case["case_id"],
            "served": served.isoformat(),
            "months": months,
            "right": right.isoformat(),
            "before_rest_days": plain_end.isoformat(),
        }
        for kind, question in ASK.items():
            answer, secs = ask(args.model, letter, question.format(served=served.isoformat()))
            got = read_date(answer)
            row[kind] = {
                "answer": got.isoformat() if got else None,
                "seconds": round(secs, 1),
                "days_off": (got - right).days if got else None,
                "tail": answer.strip()[-160:],
            }
        rows.append(row)
        print(f"[{n}/{len(cases)}] {case['case_id']} right={row['right']} "
              + " ".join(f"{k}={row[k]['answer']}({row[k]['days_off']})" for k in ASK), flush=True)
    power.stop.set()

    def score(kind: str) -> dict:
        off = [r[kind]["days_off"] for r in rows]
        return {
            "right": sum(o == 0 for o in off),
            "too_late": sum(o is not None and o > 0 for o in off),
            "too_early": sum(o is not None and o < 0 for o in off),
            "no_date": sum(o is None for o in off),
            "right_ignoring_rest_days": sum(r[kind]["answer"] in (r["right"], r["before_rest_days"]) for r in rows),
            "seconds_median": round(statistics.median(r[kind]["seconds"] for r in rows), 1),
        }

    summary = {
        "measured_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "model": args.model,
        "notices": len(rows),
        "notices_moved_by_rest_days": sum(r["right"] != r["before_rest_days"] for r in rows),
        **{kind: score(kind) for kind in ASK},
        "gpu_watts_mean": round(statistics.fmean(power.watts), 1) if power.watts else None,
    }
    args.out.mkdir(parents=True, exist_ok=True)
    name = f"model_only_deadline_{args.model.replace(':', '-').replace('/', '-')}.json"
    (args.out / name).write_text(
        json.dumps({"summary": summary, "cases": rows}, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
