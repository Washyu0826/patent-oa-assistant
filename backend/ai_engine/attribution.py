"""Which paragraph of the letter did the model use for a plain sentence?

A measuring instrument, not part of the product. It was built when the model got the
whole letter in one request. Since then a request holds only the paragraph it is about
(``explain._Reading.read_part``), so a sentence cannot rest on another one any more; the
measurements of December 2026 are about the earlier design.

The source check (source_check.py) proves the quote is in the letter. It cannot prove
that the model used it: a model can write from habit and add a quote that
happens to fit. So the model is asked again: hide one paragraph, make it say
exactly the same sentence, and read how much less likely it now finds that
sentence.

This is leave-one-out context attribution; drop and hold are scored as SelfCite
defines them (arXiv 2502.09604). It is not ContextCite, which fits a sparse model
to random ablations: a letter has about seven paragraphs, so every one of them
can simply be tried.

What it shows: which paragraph contributed most to this sentence.
What it does not show: that the sentence is right, or that the office is.

Needs a runtime that returns log-probabilities, i.e. the local model. The
sentence is forced with a one-value JSON schema, so the probabilities are the
model's own for a fixed text and no second sentence is generated.
"""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass, field

import httpx

from backend.ai_engine import explain, llm_client, notice_text, oa_analyzer
from backend.shared import time_budget
from backend.shared.config import settings

_CLAUSE_END_RE = re.compile(r"[，；。：]")
_MIN_CLAUSE_CHARS = 8


class AttributionUnavailable(RuntimeError):
    """No local model, or one that returns no log-probabilities."""


@dataclass(frozen=True)
class Likelihood:
    """How likely the model finds one fixed sentence, given a letter."""

    total: float  # sum of log-probabilities
    tokens: int

    @property
    def per_token(self) -> float:
        """Geometric mean probability of a token, 0–1."""
        return math.exp(self.total / self.tokens)


@dataclass
class Passage:
    start: int
    end: int
    drop: float  # log-probability lost when it is hidden (negative = helped)
    share: float = 0.0  # part of all positive drops


@dataclass
class Attribution:
    with_letter: Likelihood
    passages: list[Passage] = field(default_factory=list)

    @property
    def strongest(self) -> Passage:
        return max(self.passages, key=lambda p: p.drop)


def _sentence_likelihood(letter: str, issue: dict, model: str) -> Likelihood:
    answer = {"issues": [{"claims": list(issue.get("claims") or []), "plain": issue["plain"]}]}
    reply = httpx.post(
        f"{llm_client.ollama_root()}/api/chat",
        json={
            "model": model,
            "stream": False,
            "think": False,
            "logprobs": True,
            "format": {"enum": [answer]},
            "options": {"temperature": 0, "num_ctx": settings.LOCAL_NUM_CTX},
            # One request with the whole letter, as the sentences measured here were written.
            "messages": [
                {"role": "system", "content": explain._EXPLAIN_SYSTEM},
                {
                    "role": "user",
                    "content": f"通知函全文：\n{oa_analyzer._wrap_untrusted(letter)}\n\n請依規則輸出 JSON。",
                },
            ],
        },
        timeout=time_budget.budget(settings.OLLAMA_TIMEOUT_SEC),
    )
    reply.raise_for_status()
    tokens = reply.json().get("logprobs") or []
    if not tokens:
        raise AttributionUnavailable("the runtime returned no log-probabilities")
    # Only the tokens of the sentence count, not the JSON around it. Tokens are
    # matched by bytes: one Chinese character can be split over two of them.
    said = b"".join(bytes(t.get("bytes") or t["token"].encode()) for t in tokens)
    needle = json.dumps(issue["plain"], ensure_ascii=False)[1:-1].encode()
    at = said.find(needle)
    if at < 0:
        raise AttributionUnavailable("the runtime did not repeat the sentence it was given")
    total, count, pos = 0.0, 0, 0
    for t in tokens:
        size = len(bytes(t.get("bytes") or t["token"].encode()))
        if pos < at + len(needle) and pos + size > at:
            total += t["logprob"]
            count += 1
        pos += size
    return Likelihood(total, count)


def clauses(text: str, start: int, end: int) -> list[tuple[int, int]]:
    """``text[start:end]`` cut at Chinese punctuation, short pieces joined on."""
    out: list[tuple[int, int]] = []
    at = start
    for m in _CLAUSE_END_RE.finditer(text, start, end):
        if len(text[at : m.end()].strip()) >= _MIN_CLAUSE_CHARS:
            out.append((at, m.end()))
            at = m.end()
    if text[at:end].strip():
        if out and len(text[at:end].strip()) < _MIN_CLAUSE_CHARS:
            out[-1] = (out[-1][0], end)
        else:
            out.append((at, end))
    return out


def attribute(letter: str, issue: dict, spans: list[tuple[int, int]], *, model: str | None = None) -> Attribution:
    """Hide each of ``spans`` in turn. One model call per span, plus one."""
    if settings.LLM_MODE != "local":
        raise AttributionUnavailable("only the local model returns log-probabilities")
    model = model or settings.LLM_MODEL_LOCAL
    result = Attribution(_sentence_likelihood(letter, issue, model))
    for start, end in spans:
        hidden = _sentence_likelihood(letter[:start] + letter[end:], issue, model)
        result.passages.append(Passage(start, end, result.with_letter.total - hidden.total))
    gained = sum(max(0.0, p.drop) for p in result.passages)
    for p in result.passages:
        p.share = max(0.0, p.drop) / gained if gained > 0 else 0.0
    return result


def likelihood(letter: str, issue: dict, *, model: str | None = None) -> Likelihood:
    """The sentence's likelihood under any version of the letter."""
    if settings.LLM_MODE != "local":
        raise AttributionUnavailable("only the local model returns log-probabilities")
    return _sentence_likelihood(letter, issue, model or settings.LLM_MODEL_LOCAL)


def cited_paragraph(letter: str, quote: str) -> tuple[int, int] | None:
    """The numbered paragraph the quote was cut from."""
    span = notice_text.NoticeIndex(letter).locate(quote)
    if span is None:
        return None
    return next(((a, b) for a, b in notice_text.paragraphs(letter) if a < span[1] and b > span[0]), None)
