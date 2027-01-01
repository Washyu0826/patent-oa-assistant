"""The call to the local model (Ollama's native API).

A notice longer than the model's context used to be cut off, or answered with an
error the product covered with canned sentences. Each way of not getting a whole
answer has a test here, and so does what must never stand in for one.
"""

from __future__ import annotations

import contextlib
import re
import threading
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest

from backend.ai_engine import llm_client
from backend.shared import metrics, readiness
from backend.shared.config import settings

WHOLE = {
    "message": {"content": '{"issues": []}'},
    "done_reason": "stop",
    "prompt_eval_count": 1200,
    "eval_count": 80,
}


@pytest.fixture()
def ollama(monkeypatch):
    """Answers with ``replies`` in turn and keeps what it was sent."""

    class Server:
        def __init__(self):
            self.replies = [(200, WHOLE)]
            self.sent: list[tuple[str, dict]] = []

        def post(self, url, *, json, timeout):
            self.sent.append((url, json))
            status, body = self.replies[min(len(self.sent), len(self.replies)) - 1]
            return httpx.Response(status, json=body, request=httpx.Request("POST", url))

    server = Server()
    monkeypatch.setattr(httpx, "post", server.post)
    monkeypatch.setattr(settings, "OLLAMA_BASE_URL", "http://ollama.test:11434/v1")
    monkeypatch.setattr(settings, "LLM_MODE", "local")
    return server


def _ask(intent="explain_oa"):
    return llm_client.chat(system="s", user="u", intent=intent, security_level="confidential")


def test_the_context_length_goes_with_every_call(ollama):
    """Left out, Ollama takes 4,096 tokens and drops the beginning of a long prompt."""
    answer = _ask()
    url, body = ollama.sent[0]
    assert url == "http://ollama.test:11434/api/chat"
    assert body["options"]["num_ctx"] == settings.LOCAL_NUM_CTX
    assert body["truncate"] is False
    assert body["keep_alive"] == settings.OLLAMA_KEEP_ALIVE
    assert (answer.prompt_tokens, answer.completion_tokens) == (1200, 80)


def test_two_questions_of_one_kind_are_never_asked_side_by_side(ollama, monkeypatch):
    """The model server has a place for each kind, with its instructions still read; two of
    one kind would take both places."""
    at_once, most, side_by_side = Counter(), Counter(), threading.Barrier(2)

    def post(url, *, json, timeout):
        kind = json["format"]["required"][0]
        at_once[kind] += 1
        most[kind] = max(most[kind], at_once[kind])
        with contextlib.suppress(threading.BrokenBarrierError):
            side_by_side.wait(5)  # the model writes until the other kind is there too
        at_once[kind] -= 1
        return httpx.Response(200, json=WHOLE, request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx, "post", post)
    with ThreadPoolExecutor(4) as threads:
        list(threads.map(_ask, ["explain_oa", "explain_oa", "second_read", "second_read"]))
    assert most == {"issues": 1, "reason": 1}
    assert not side_by_side.broken  # the two kinds were


@pytest.mark.parametrize("intent", sorted(llm_client.APPLICANT_INTENTS))
def test_what_an_applicant_reads_is_steady_and_has_a_fixed_shape(ollama, intent):
    """The small model drops keys when any JSON will do, and claim numbers came back
    as text."""
    _ask(intent)
    body = ollama.sent[0][1]
    assert body["options"]["temperature"] == 0
    assert body["format"] == llm_client._local_form(intent)


def _texts(form: dict):
    if form["type"] == "object":
        for part in form["properties"].values():
            yield from _texts(part)
    elif form["type"] == "array":
        yield from _texts(form["items"])
    elif form["type"] == "string" and "enum" not in form:
        yield form["pattern"]


def test_no_text_in_an_answer_can_go_on_for_ever():
    """It left out a quote and wrote brackets inside the sentence for 110 seconds."""
    for intent in llm_client.APPLICANT_INTENTS:
        for pattern in _texts(llm_client._local_form(intent)):
            assert re.fullmatch(pattern, "你的快拆座跟引證 3 是一樣的。")
            assert not re.fullmatch(pattern, "一樣的。" + "}]}_" * 3)
            assert not re.fullmatch(pattern, "一" * 200 + "。")


def test_after_the_full_stop_a_sentence_is_over():
    plain = llm_client._local_form("explain_oa")["properties"]["issues"]["items"]["properties"]["plain"]["pattern"]
    good = "你要求「熱阻小於 0.1 K/W」（25 °C、≥ 3 μm），但說明書只做到 0.35 K/W，撐不起這麼大的範圍。"
    assert re.fullmatch(plain, good)
    for more in ("catalyzed", "퓸", "還有一句。"):
        assert not re.fullmatch(plain, good + more)
    assert not re.fullmatch(plain, good.rstrip("。"))


def test_the_schemas_ask_for_what_the_check_needs():
    issue = llm_client._output_schema("explain_oa")["properties"]["issues"]["items"]["properties"]
    assert issue["claims"]["items"] == {"type": "integer"}
    verdict = llm_client._output_schema("second_read")
    assert "verdict" in verdict["required"]
    assert verdict["properties"]["verdict"]["enum"] == ["ok", "wrong_reason", "turned", "added"]


def test_a_crash_while_loading_is_tried_once_more(ollama):
    ollama.replies = [(500, {"error": "llama-server process has terminated"}), (200, WHOLE)]
    assert _ask().text == '{"issues": []}'
    assert len(ollama.sent) == 2


@pytest.mark.parametrize(
    ("replies", "error", "calls"),
    [
        ([(500, {"error": "out of memory"})], llm_client.LocalModelError, 2),
        ([(404, {"error": "model not found"})], llm_client.LocalModelError, 1),
        (
            [(400, {"error": "request (5240 tokens) exceeds the available context size (2048 tokens)"})],
            llm_client.LocalContextExceeded,
            1,
        ),
        # An answer that broke off half way is not an answer.
        ([(200, {**WHOLE, "done_reason": "length"})], llm_client.LocalContextExceeded, 1),
    ],
)
@pytest.mark.parametrize("intent", sorted(llm_client.APPLICANT_INTENTS))
def test_an_applicant_is_never_shown_a_canned_sentence(ollama, replies, error, calls, intent):
    ollama.replies = replies
    with pytest.raises(error):
        _ask(intent)
    assert len(ollama.sent) == calls


def test_nothing_listening_is_not_covered_up_either(monkeypatch):
    def refused(url, **_kw):
        raise httpx.ConnectError("connection refused")

    monkeypatch.setattr(httpx, "post", refused)
    monkeypatch.setattr(settings, "LLM_MODE", "local")
    with pytest.raises(llm_client.LocalModelError):
        _ask()
    # The attorney's draft keeps its labelled stand-in.
    assert _ask("draft_response").model.endswith("-DEGRADED-mock")


@pytest.mark.parametrize(
    ("replies", "counted"),
    [
        ([(500, {"error": "out of memory"})], 1),
        ([(404, {"error": "model not found"})], 1),
        ([(200, WHOLE)], 0),
        # This part of the notice is too long. The model is well.
        ([(200, {**WHOLE, "done_reason": "length"})], 0),
    ],
)
def test_an_outage_is_counted(ollama, replies, counted):
    """The reader gets a 200 with the notice itself. During a full outage the error
    counter stayed at zero."""
    ollama.replies = replies
    label = {"model": settings.LLM_MODEL_LOCAL}
    before = metrics.LLM_ERRORS.get(label)
    with contextlib.suppress(llm_client.LocalModelError):
        _ask()
    assert metrics.LLM_ERRORS.get(label) - before == counted


@pytest.mark.parametrize(
    ("configured", "installed", "ready"),
    [
        ("gemma4:12b-it-qat", ["gemma4:12b-it-qat", "qwen2.5:7b"], True),
        ("gemma4:12b-it-qat", ["gemma4:e2b-it-qat"], False),
        ("gemma4:12b-it-qat", [], False),
        ("mymodel", ["mymodel:latest"], True),  # as Ollama fills a missing tag
    ],
)
def test_ready_only_with_the_configured_model(monkeypatch, configured, installed, ready):
    from backend.ai_engine import main

    def listed(url, **_kw):
        body = {"object": "list", "data": [{"id": name} for name in installed]}
        return httpx.Response(200, json=body, request=httpx.Request("GET", url))

    monkeypatch.setattr(httpx, "get", listed)
    monkeypatch.setattr(settings, "LLM_MODE", "local")
    monkeypatch.setattr(settings, "LLM_MODEL_LOCAL", configured)
    monkeypatch.setattr(main, "_warmup_ready", lambda: None)
    _, checks = readiness.ReadinessProbe(main._readiness_checks).check()
    assert checks == {"warmup": True, "ollama": True, "local_model": ready}
