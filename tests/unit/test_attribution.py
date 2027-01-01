"""Context attribution: which passage of the letter a sentence rests on.

The runtime is faked: it "finds" the forced sentence likely only while the
passage it depends on is still in the letter it was sent.
"""

from __future__ import annotations

import json
import math

import pytest

from backend.ai_engine import attribution, notice_text
from tests.unit.test_explain_oa import GOOD_1, NOTICE

KEY = "依引證一及引證二之組合即可輕易完成"


class _Reply:
    def __init__(self, body):
        self._body = body

    def raise_for_status(self):
        return None

    def json(self):
        return self._body


@pytest.fixture
def runtime(monkeypatch):
    """Answers like the local runtime; ``calls`` keeps every letter it was sent."""
    calls: list[str] = []

    def post(_url, *, json: dict, timeout):  # noqa: A002 — httpx' own name
        letter = json["messages"][1]["content"]
        calls.append(letter)
        answer = _dump(json["format"]["enum"][0])
        lp = -0.5 if KEY in letter else -3.0
        inside = answer.index(GOOD_1["plain"])
        tokens = []
        for i, ch in enumerate(answer):
            here = inside <= i < inside + len(GOOD_1["plain"])
            raw = ch.encode()
            # The first character arrives split over two tokens, as real ones do.
            pieces = [raw[:1], raw[1:]] if i == inside else [raw]
            tokens += [{"token": "?", "bytes": list(p), "logprob": lp if here else -50.0} for p in pieces]
        return _Reply({"logprobs": tokens})

    monkeypatch.setattr(attribution.httpx, "post", post)
    monkeypatch.setattr(attribution.settings, "LLM_MODE", "local", raising=False)
    return calls


def _dump(value) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def test_only_the_sentence_counts_not_the_json_around_it(runtime):
    got = attribution.likelihood(NOTICE, GOOD_1)
    assert got.tokens == len(GOOD_1["plain"]) + 1  # one character came in two pieces
    assert got.per_token == pytest.approx(math.exp(-0.5))


def test_the_passage_it_rests_on_stands_out(runtime):
    paras = notice_text.paragraphs(NOTICE)
    a = attribution.attribute(NOTICE, GOOD_1, paras)
    cited = attribution.cited_paragraph(NOTICE, GOOD_1["quote"])
    assert (a.strongest.start, a.strongest.end) == cited
    assert a.strongest.share == pytest.approx(1.0)
    assert all(p.drop == pytest.approx(0) for p in a.passages if (p.start, p.end) != cited)
    # The passage was really taken out of the letter that was sent.
    assert len(runtime) == 1 + len(paras)
    assert sum(KEY not in letter for letter in runtime) == 1


def test_sufficiency_uses_the_paragraph_alone(runtime):
    a, b = attribution.cited_paragraph(NOTICE, GOOD_1["quote"])
    assert attribution.likelihood(NOTICE[a:b], GOOD_1).per_token == pytest.approx(math.exp(-0.5))
    assert attribution.likelihood(NOTICE[:a], GOOD_1).per_token == pytest.approx(math.exp(-3.0))


def test_clauses_cover_the_paragraph_without_gaps():
    a, b = attribution.cited_paragraph(NOTICE, GOOD_1["quote"])
    parts = attribution.clauses(NOTICE, a, b)
    assert parts[0][0] == a and parts[-1][1] == b
    assert all(x[1] == y[0] for x, y in zip(parts, parts[1:], strict=False))
    assert any(KEY in NOTICE[s:e] for s, e in parts)


def test_no_probabilities_is_said_not_guessed(runtime, monkeypatch):
    monkeypatch.setattr(attribution.httpx, "post", lambda *a, **k: _Reply({"message": {}}))
    with pytest.raises(attribution.AttributionUnavailable):
        attribution.likelihood(NOTICE, GOOD_1)


@pytest.mark.parametrize("mode", ["mock", "anthropic", "dify"])
def test_only_the_local_model_is_ever_asked(monkeypatch, mode):
    """A cloud call here would send the letter out (invariant #7)."""
    monkeypatch.setattr(attribution.settings, "LLM_MODE", mode, raising=False)
    monkeypatch.setattr(attribution.httpx, "post", lambda *a, **k: pytest.fail("called out"))
    with pytest.raises(attribution.AttributionUnavailable):
        attribution.attribute(NOTICE, GOOD_1, notice_text.paragraphs(NOTICE))
