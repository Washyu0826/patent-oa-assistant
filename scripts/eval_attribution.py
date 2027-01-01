"""Did the model use the paragraph it points at, or is the quote decoration?

About the design of December 2026, when the model got the whole notice in one request.
Now a request holds only the passage it is about, and a sentence cannot rest on another.

Leave-one-out context attribution, scored with SelfCite's probability drop and
hold. For every plain sentence the local model wrote (plain_explanations_*.json)
the same sentence is scored again

* with each numbered paragraph of the letter hidden in turn (drop): is the
  paragraph we quote the one whose absence hurts most?
* with only the quoted paragraph left (hold): is that enough on its own?
* with no letter at all: what the model would say from habit.

Report ``letters_with_a_choice``, not ``all_sentences``: where the letter raises a
single objection every other paragraph is boilerplate and a hit is almost free.
``expected_by_guessing`` is what picking one of the objection paragraphs at random
would score.

The unit people can read is the average probability per token of a FIXED sentence
(geometric mean). It says how readily the model would use these words, NOT how
likely the sentence is to be right.

Only letters with two or more objections are measured unless ``--all`` is given.

    LLM_MODE=local LLM_MODEL_LOCAL=gemma4:12b-it-qat python scripts/eval_attribution.py \
        --statements docs/evaluation/plain_explanations_gemma4-12b-it-qat_2026-12-31.json \
        --out tmp/evaluation

About ten model calls per sentence. Every sentence is written as it is measured
(attribution.jsonl); run the same command again to go on after an interruption.

The runtime keeps the prompts it has seen in main memory, up to 8 GB, and ten new
ones a sentence fill that quickly; so do its checkpoints of 320 MB each. On a small
machine measure against a server of its own that keeps neither:
LLAMA_ARG_CACHE_RAM=0 LLAMA_ARG_CTX_CHECKPOINTS=0 OLLAMA_HOST=127.0.0.1:11435 ollama serve,
and OLLAMA_BASE_URL=http://127.0.0.1:11435/v1 here.
"""

from __future__ import annotations

import argparse
import json
import math
import statistics
import sys
import time
from datetime import datetime
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import scripts.recorded_model  # noqa: E402, F401  (a secret for the settings)

# isort: split

from backend.ai_engine import attribution, notice_text  # noqa: E402
from backend.shared.config import settings  # noqa: E402


def read_letter(case_id: str) -> str:
    return (ROOT / "data/cases" / case_id / "oa.txt").read_text(encoding="utf-8")


def objections_in(case_id: str) -> int:
    return len(notice_text.objections_in(read_letter(case_id)))


def measure(case_id: str, issue: dict) -> dict:
    letter = read_letter(case_id)
    paragraphs = notice_text.paragraphs(letter)
    cited = attribution.cited_paragraph(letter, issue["quote"])
    assert cited is not None
    t0 = time.monotonic()
    a = attribution.attribute(letter, issue, paragraphs)
    alone = attribution.likelihood(letter[cited[0] : cited[1]], issue)
    nothing = attribution.likelihood("", issue)
    drops = {(p.start, p.end): p.drop for p in a.passages}
    others = [d for span, d in drops.items() if span != cited]
    return {
        "case_id": case_id,
        "plain": issue["plain"],
        "tokens": a.with_letter.tokens,
        "paragraphs": len(paragraphs),
        "objection_paragraphs": len(notice_text.objections_in(letter)),
        "quoted_paragraph_has_largest_drop": drops[cited] > max(others),
        "rank_of_quoted_paragraph": 1 + sum(d >= drops[cited] for d in others),
        "logprob_whole_letter": round(a.with_letter.total, 2),
        "drop_quoted_paragraph": round(drops[cited], 2),
        "drop_strongest_other": round(max(others), 2),
        "logprob_only_quoted_paragraph": round(alone.total, 2),
        "logprob_no_letter": round(nothing.total, 2),
        "seconds": round(time.monotonic() - t0, 1),
    }


def unload() -> None:
    """Empties the runtime's memory of earlier prompts (see the note on top)."""
    base = settings.OLLAMA_BASE_URL.rstrip("/").removesuffix("/v1")
    httpx.post(f"{base}/api/generate", json={"model": settings.LLM_MODEL_LOCAL, "keep_alive": 0}, timeout=60)
    time.sleep(3)


def with_patience(case_id: str, issue: dict) -> dict:
    """Out of memory the runtime answers 500, or 200 with half a reply."""
    for attempt in range(1, 7):
        try:
            return measure(case_id, issue)
        except (attribution.AttributionUnavailable, httpx.HTTPError) as exc:
            if attempt == 6:
                raise
            print(f"  {case_id}: {exc.__class__.__name__}, trying again", flush=True)
            unload()
            time.sleep(15)
    raise AssertionError


def group(rows: list[dict]) -> dict:
    def per_token(logprob) -> float:
        return round(statistics.median(math.exp(logprob(r) / r["tokens"]) for r in rows), 3)

    return {
        "sentences": len(rows),
        "letters": len({r["case_id"] for r in rows}),
        "quoted_paragraph_has_largest_drop": sum(r["quoted_paragraph_has_largest_drop"] for r in rows),
        "expected_by_guessing": round(sum(1 / max(1, r["objection_paragraphs"]) for r in rows), 1),
        "average_probability_per_token": {
            "whole_letter": per_token(lambda r: r["logprob_whole_letter"]),
            "without_quoted_paragraph": per_token(lambda r: r["logprob_whole_letter"] - r["drop_quoted_paragraph"]),
            "without_strongest_other": per_token(lambda r: r["logprob_whole_letter"] - r["drop_strongest_other"]),
            "only_quoted_paragraph": per_token(lambda r: r["logprob_only_quoted_paragraph"]),
            "no_letter": per_token(lambda r: r["logprob_no_letter"]),
        },
        "drop_quoted_paragraph_median": round(statistics.median(r["drop_quoted_paragraph"] for r in rows), 1),
        "drop_strongest_other_median": round(statistics.median(r["drop_strongest_other"] for r in rows), 1),
        "hold_median": round(
            statistics.median(r["logprob_only_quoted_paragraph"] - r["logprob_whole_letter"] for r in rows), 1
        ),
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--statements", type=Path, required=True)
    ap.add_argument("--out", type=Path, default=ROOT / "data" / "eval")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument(
        "--all",
        action="store_true",
        help="also the letters with a single objection, where a hit is almost free (an hour more)",
    )
    args = ap.parse_args()

    cases = json.loads(args.statements.read_text(encoding="utf-8"))["cases"]
    if not args.all:
        cases = [c for c in cases if objections_in(c["case_id"]) >= 2]
    todo = [(c["case_id"], i) for c in cases for i in c["issues"]][: args.limit or None]
    args.out.mkdir(parents=True, exist_ok=True)
    partial = args.out / "attribution.jsonl"
    done = {}
    if partial.exists():
        for line in partial.read_text(encoding="utf-8").splitlines():
            row = json.loads(line)
            done[(row["case_id"], row["plain"])] = row
    rows = []
    for n, (case_id, issue) in enumerate(todo, 1):
        row = done.get((case_id, issue["plain"]))
        if row is None:
            row = with_patience(case_id, issue)
            with partial.open("a", encoding="utf-8") as f:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
        rows.append(row)
        print(
            f"[{n}/{len(todo)}] {case_id} rank={row['rank_of_quoted_paragraph']}/{row['paragraphs']}"
            f" drop={row['drop_quoted_paragraph']} other={row['drop_strongest_other']} {row['seconds']}s",
            flush=True,
        )

    choice = [r for r in rows if r["objection_paragraphs"] >= 2]
    summary = {
        "measured_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "method": "leave-one-out context attribution; probability drop and hold as defined by SelfCite (arXiv 2502.09604)",
        "model": settings.LLM_MODEL_LOCAL,
        "statements_from": args.statements.name,
        "letters_with_a_choice": group(choice) if choice else None,
        "all_sentences": group(rows) if args.all else None,
        "seconds_per_sentence_median": round(statistics.median(r["seconds"] for r in rows), 1),
    }
    (args.out / "attribution.json").write_text(
        json.dumps({"summary": summary, "sentences": rows}, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
