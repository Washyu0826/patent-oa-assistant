"""Several readers at once: how long does each of them wait?

Sends synthetic TIPO notices (data/cases) through a running gateway as guests, a fixed
number of them at a time, and times what a reader sees: the first line (date, claims,
the objections in the notice's own words), the first explained sentence, all sentences,
and the end, comparison tables included.

The gateway needs GUEST_ACCESS_ENABLED=true and, for more than ten readers, a higher
LOGIN_RPM. With LLM_MODE=mock the same run shows what the services carry without
a model.

    python scripts/load_notices.py --levels 1 2 4 8 --notices 8 --out load.json
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
MARKS = ("first_line", "first_sentence", "explained", "finished")
_NOTICES_PER_GUEST = 20  # stays below 30 requests a minute for one guest


def tipo_notices() -> list[str]:
    texts = (p.read_text(encoding="utf-8") for p in sorted((ROOT / "data" / "cases").glob("CASE-DEMO-*/oa.txt")))
    return [t for t in texts if "智慧財產局" in t]


def read_one(client: httpx.Client, token: str, text: str) -> dict:
    body = {
        "oa_text": text,
        "case_id": "CASE-MY-001",
        "target_patent_no": "TW115999042",
        "audience": "inventor",
        "service_date": "2026-12-09",
    }
    seen: dict[str, float] = {}
    objections = 0
    started = time.monotonic()
    try:
        with client.stream(
            "POST", "/v1/oa/explain", json=body, headers={"Authorization": f"Bearer {token}"}
        ) as reply:
            if reply.status_code != 200:
                return {"failed": f"{reply.status_code} {reply.read().decode()[:200]}"}
            for line in reply.iter_lines():
                now = time.monotonic() - started
                step = json.loads(line)
                if "error" in step:
                    return {"failed": step["error"]}
                if "done" in step:
                    return {**seen, "finished": now}
                explanation = step["plain_explanation"]
                seen.setdefault("first_line", now)
                # Only the first line carries them; later lines carry what grows.
                objections = len(explanation.get("objections") or ()) or objections
                if explanation["issues"]:
                    seen.setdefault("first_sentence", now)
                if explanation["asked"] >= objections:
                    seen.setdefault("explained", now)
    except httpx.HTTPError as exc:
        return {"failed": repr(exc)[:200]}
    return {"failed": "the answer broke off"}


def percentile(values: list[float], q: float) -> float | None:
    ordered = sorted(values)
    return round(ordered[min(len(ordered) - 1, int(q * len(ordered)))], 2) if ordered else None


def sign_in(client: httpx.Client) -> str:
    reply = client.post("/v1/auth/guest")
    reply.raise_for_status()
    return reply.json()["token"]


def run(client: httpx.Client, texts: list[str], at_once: int, notices: int) -> dict:
    """``at_once`` people, each with one notice after the other: the line at the model
    counts people, so eight notices of one guest would not be eight readers."""
    notices = max(notices, at_once)
    guests = [sign_in(client) for _ in range(at_once)]
    todo = iter(range(notices))

    def reader(token: str) -> list[dict]:
        rows: list[dict] = []
        for i in todo:
            if rows and len(rows) % _NOTICES_PER_GUEST == 0:
                token = sign_in(client)
            rows.append(read_one(client, token, texts[i % len(texts)]))
        return rows

    started = time.monotonic()
    with ThreadPoolExecutor(at_once) as pool:
        rows = [row for rows in pool.map(reader, guests) for row in rows]
    wall = time.monotonic() - started
    good = [r for r in rows if "failed" not in r]
    result = {"at_once": at_once, "notices": notices, "answered": len(good), "per_hour": round(3600 * len(good) / wall)}
    for mark in MARKS:
        times = [r[mark] for r in good if mark in r]
        result[mark] = {"p50": percentile(times, 0.5), "p95": percentile(times, 0.95)}
    if failed := sorted({r["failed"] for r in rows if "failed" in r}):
        result["failed"] = failed[:5]
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--gateway", default="http://127.0.0.1:8010")
    parser.add_argument("--levels", type=int, nargs="+", default=[1, 2, 4, 8], help="readers at once")
    parser.add_argument("--notices", type=int, default=8, help="notices for each level")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()

    texts = tipo_notices()[: args.notices]
    results = []
    with httpx.Client(
        base_url=args.gateway,
        timeout=httpx.Timeout(1800, connect=30),
        limits=httpx.Limits(max_connections=None),
    ) as client:
        for level in args.levels:
            results.append(run(client, texts, level, args.notices))
            print(json.dumps(results[-1], ensure_ascii=False), flush=True)
    if args.out:
        args.out.write_text(json.dumps(results, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    if any("failed" in r for r in results):
        sys.exit("some notices were not answered")


if __name__ == "__main__":
    main()
