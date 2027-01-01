"""A reader who closes the page must not keep the model busy.

Over a real socket and the real server: a request built by hand passed while
uvicorn went on to the end of the notice, 32 model calls for nobody."""

from __future__ import annotations

import asyncio
import functools
import json
import socket
import threading
import time

import httpx
import pytest
import uvicorn

from backend.shared.config import settings
from backend.shared.models import PlainExplanation

NOTICE = "本案請求項 1 有不符專利法第 22 條第 2 項之情形。"
STEPS = 200


@pytest.fixture()
def serve():
    running = []

    def _serve(app) -> str:
        sock = socket.socket()
        sock.bind(("127.0.0.1", 0))
        server = uvicorn.Server(uvicorn.Config(app, log_level="warning", lifespan="off"))
        thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        running.append((server, thread))
        until = time.monotonic() + 10
        while not server.started:
            assert time.monotonic() < until, "the server did not start"
            time.sleep(0.02)
        return f"http://127.0.0.1:{sock.getsockname()[1]}"

    yield _serve
    for server, thread in running:
        server.should_exit = True
        thread.join(10)


def _read_one_line_and_leave(url: str, body: dict, headers: dict | None = None) -> dict:
    with httpx.stream("POST", url, json=body, headers=headers, timeout=20) as r:
        assert r.status_code == 200, r.read()
        return json.loads(next(r.iter_lines()))


def _settles(count: list) -> int:
    """How far the work got once it no longer moves."""
    until, last = time.monotonic() + 8, -1
    while time.monotonic() < until and last != len(count):
        last = len(count)
        time.sleep(0.4)
    return len(count)


class SlowModel:
    """In place of ``explain.Explainer``: every question takes ``seconds``."""

    asked: list[str] = []
    hurry = threading.Event()

    def __init__(self, oa_text: str, _level: str, *, questions: int, seconds: float, extra_issues=None):
        self.objections, self._text, self._questions, self._seconds, self._n = [], oa_text, questions, seconds, 0

    def questions(self):
        for _ in range(self._questions):
            yield self._ask

    def _ask(self):
        self.hurry.wait(self._seconds)  # the model is writing
        self._n += 1
        SlowModel.asked.append(self._text)

    def so_far(self):
        return PlainExplanation(asked=self._n), {"prompt_tokens": self._n}


@pytest.fixture()
def engine(serve, ai_engine_app, monkeypatch):
    """``engine(room, questions, seconds)``: the real server with a slow model behind it."""
    from backend.ai_engine import main, model_queue

    SlowModel.asked = []
    SlowModel.hurry.clear()

    def _start(*, room: int = 40, questions: int = STEPS, seconds: float = 0.05):
        monkeypatch.setattr(
            main.explain, "Explainer", functools.partial(SlowModel, questions=questions, seconds=seconds)
        )
        line = model_queue.ModelLine(room=room)
        monkeypatch.setattr(model_queue, "LINE", line)
        return serve(ai_engine_app) + "/v1/explain_oa", line

    return _start


ENGINE_HEADERS = {"X-Internal-Token": settings.INTERNAL_TOKEN} if settings.INTERNAL_TOKEN else None


def _ask(text: str = NOTICE, reader: str = "") -> dict:
    return {
        "tenant_id": "tenant_self", "case_id": "CASE-MY-001", "target_patent_no": "TW1", "oa_text": text, "reader": reader,
    }  # fmt: skip


def test_the_engine_stops_reading(engine, monkeypatch):
    from backend.ai_engine import main

    spent = []
    monkeypatch.setattr(main.metrics, "record_llm_usage", spent.append)
    url, line = engine()
    assert "oa" in _read_one_line_and_leave(url, _ask(), ENGINE_HEADERS)
    assert _settles(SlowModel.asked) < STEPS / 4
    assert len(spent) == 1  # what was spent is counted all the same
    assert len(line) == 0  # and nobody waits behind a reader who is gone


def _read(url: str, body: dict, lines: list, then=lambda line: None) -> None:
    with httpx.stream("POST", url, json=body, headers=ENGINE_HEADERS, timeout=20) as r:
        for raw in r.iter_lines():
            lines.append((time.monotonic(), json.loads(raw)["explanation"]))
            then(lines[-1][1])


def test_whoever_waits_sees_the_rules_at_once_and_their_place_in_the_line(engine):
    url, line = engine(questions=3, seconds=0.4)
    readers = {name: [] for name in "abc"}
    threads = []
    for name, lines in readers.items():
        threads.append(threading.Thread(target=_read, args=(url, _ask(name, name), lines)))
        threads[-1].start()
        until = time.monotonic() + 5
        while not lines:  # the next one comes when this one has the first line
            assert time.monotonic() < until
            time.sleep(0.005)
    for t in threads:
        t.join(20)
    # Everybody has a first answer before anybody has a second one.
    assert sorted(SlowModel.asked[:3]) == ["a", "b", "c"]
    ahead = {name: [e["ahead"] for _t, e in lines if not e["asked"]] for name, lines in readers.items()}
    # What rules read, the places in the line, and 0 again when the turn has come.
    assert ahead == {"a": [0, 0], "b": [0, 1, 0], "c": [0, 2, 1, 0]}
    assert all(lines[-1][1]["asked"] == 3 for lines in readers.values())
    assert len(line) == 0


def test_many_who_wait_do_not_hold_up_the_first_line_of_the_next(engine):
    """It took 17 s with 40 notices being read: each of them held a thread."""
    url, _line = engine(room=60, questions=1, seconds=30)
    leave = threading.Event()

    def _waits(n: int) -> None:
        with httpx.stream("POST", url, json=_ask(reader=str(n)), headers=ENGINE_HEADERS, timeout=60) as r:
            next(r.iter_lines())
            there.release()
            leave.wait(30)

    there = threading.Semaphore(0)
    threads = [threading.Thread(target=_waits, args=(n,), daemon=True) for n in range(50)]
    for t in threads:
        t.start()
    for _ in threads:
        assert there.acquire(timeout=20)
    started = time.monotonic()
    _read_one_line_and_leave(url, _ask(reader="next"), ENGINE_HEADERS)
    took = time.monotonic() - started
    leave.set()
    SlowModel.hurry.set()
    assert took < 2


def test_a_full_line_says_so_and_gives_what_needs_no_model(engine):
    url, line = engine(room=1, questions=3, seconds=0.3)
    first, second = [], []
    reader = threading.Thread(target=_read, args=(url, _ask("a", "a"), first))
    reader.start()
    until = time.monotonic() + 5
    while not len(line):
        assert time.monotonic() < until
        time.sleep(0.005)
    _read(url, _ask("b", "b"), second)
    reader.join(20)
    assert [e["busy"] for _t, e in second] == [False, True]
    assert second[-1][1]["unanswered"] == 1
    assert first[-1][1]["asked"] == 3 and "b" not in SlowModel.asked


def test_the_gateway_hangs_up_on_the_engine(serve, gateway_app, gateway_client, patched_ai_engine, monkeypatch):
    from backend.gateway import main

    monkeypatch.setattr(settings, "GUEST_ACCESS_ENABLED", True)
    token = gateway_client.post("/v1/auth/guest").json()["token"]
    real, asked, closed = main.explain_steps, [], threading.Event()

    async def _slow(*a, **kw):
        steps = real(*a, **kw)
        first = await anext(steps)
        await steps.aclose()
        try:
            for n in range(STEPS):
                yield first
                asked.append(n)
                await asyncio.sleep(0.05)
        finally:
            closed.set()

    monkeypatch.setattr(main, "explain_steps", _slow)
    body = {"oa_text": NOTICE, "case_id": "CASE-MY-001", "target_patent_no": "TW1", "audience": "inventor"}
    line = _read_one_line_and_leave(
        serve(gateway_app) + "/v1/oa/explain", body, {"Authorization": f"Bearer {token}"}
    )
    assert line["plain_explanation"]
    assert closed.wait(8)
    assert _settles(asked) < STEPS / 4
