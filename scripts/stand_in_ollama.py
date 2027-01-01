"""An Ollama without a model, for load tests and rehearsals.

It answers what the engine's own stand-in answers, after as long as gemma4:12b-it-qat took
on the RTX 3060 (docs/evaluation/side_by_side_2027-01-01.json), and like it the more slowly
the more questions it answers at once. Waiting and queueing are then the real ones; the
words are not.

    python scripts/stand_in_ollama.py --port 11436
"""

from __future__ import annotations

import argparse
import sys
import threading
import time
from pathlib import Path

import uvicorn
from fastapi import FastAPI, Request
from fastapi.concurrency import run_in_threadpool

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend.ai_engine import llm_client  # noqa: E402

MODEL = "gemma4:12b-it-qat"
SECONDS = {"explain_oa": 1.9, "second_read": 1.5, "compare_claims": 2.4}  # alone on the card
# How fast each answer is written with 1, 2, 3 and 4 at once: 38, 30, 22 and 16 tokens a second.
SPEED = (1.0, 0.78, 0.58, 0.42)
# The system prompt says which question it is.
_SAYS = {"第二位讀者": "second_read", "整理成一張對照表": "compare_claims"}


class Card:
    def __init__(self, places: int):
        self._places, self._writing, self._lock = threading.Semaphore(places), 0, threading.Lock()

    def _count(self, change: int) -> None:
        with self._lock:
            self._writing += change

    def write(self, seconds: float) -> None:
        with self._places:
            self._count(1)
            now = time.monotonic()
            while seconds > 0:
                time.sleep(0.02)
                before, now = now, time.monotonic()
                seconds -= (now - before) * SPEED[min(self._writing, len(SPEED)) - 1]
            self._count(-1)


card = Card(3)
app = FastAPI()


def answer(system: str, user: str) -> dict:
    intent = next((i for words, i in _SAYS.items() if words in system), "explain_oa")
    card.write(SECONDS[intent])
    if intent == "second_read":
        text = '{"reason":"太容易想到","original":"引證 1 已揭露","turned":"","added":"","verdict":"ok"}'
    else:
        text = llm_client.MockLLM().chat(system, user, intent, "").text
    return {"message": {"content": text}, "done_reason": "stop", "prompt_eval_count": 900, "eval_count": 120}


@app.post("/api/chat")
async def chat(request: Request):
    system, user = (await request.json())["messages"][:2]
    return await run_in_threadpool(answer, system["content"], user["content"])


@app.get("/v1/models")
def models():
    return {"data": [{"id": MODEL}]}


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=11436)
    ap.add_argument("--places", type=int, default=3, help="OLLAMA_NUM_PARALLEL")
    args = ap.parse_args()
    card = Card(args.places)
    uvicorn.run(app, host=args.host, port=args.port, log_level="warning")
