"""The local model's answers to an exam, kept.

With them anybody can sit the exam again without a graphics card: after a change to a rule
the same answers go through the new rules, and the marks say whether it got better or worse.

An answer is looked up by everything the model was sent: both layers of instructions, the
passage, and the form the answer must have. One changed word in a prompt and its answers are
gone. They have to be asked for again on a computer with the model, and the new file shows in
the diff, so a prompt cannot change unexamined.

    with RecordedModel(path):            # answers from the file; NotRecorded for any other question
        explain.explain_oa(text)
    with RecordedModel(path, ask=True):  # what is missing is asked for and kept at once
        ...
"""

from __future__ import annotations

import hashlib
import json
import os
import threading
import time
from pathlib import Path
from unittest import mock

# The marker against leaked instructions is keyed with the installation's secret, and it is
# part of what the model reads: in an exam it has to be the same everywhere. No service is
# started here, so nothing is protected by it.
_SECRET = "exam-0123456789abcdef-0123456789abcdef"
os.environ.setdefault("JWT_SECRET", _SECRET)
if os.environ.get("LLM_MODE", "mock") != "mock":  # the settings ask for this one then
    os.environ.setdefault("AUDIT_HMAC_KEY", _SECRET)

from backend.ai_engine import llm_client  # noqa: E402
from backend.shared.config import settings  # noqa: E402


class NotRecorded(BaseException):
    """Nobody has asked the model this. Not an Exception: the product takes those for a model
    that does not answer, and goes on without it."""


_AS_IN_THE_PRODUCT = {
    "LLM_MODE": "local",
    "JWT_SECRET": _SECRET,
    "EXPLAIN_SECOND_READER": True,
    "INJECTION_GUARD_ENABLED": True,
}


def made_with() -> dict:
    """What shapes an answer besides the question: as the settings have it now."""
    return {
        "model": settings.LLM_MODEL_LOCAL,
        "thinking": settings.LOCAL_REASONING_EFFORT,
        "context": settings.LOCAL_NUM_CTX,
    }


def _question(system: str, user: str, intent: str) -> str:
    form = json.dumps(llm_client._local_form(intent), ensure_ascii=False)
    return hashlib.sha256("\0".join((intent, form, system, user)).encode()).hexdigest()[:32]


def _line(answer: dict) -> str:
    return json.dumps(answer, ensure_ascii=False) + "\n"


class RecordedModel:
    def __init__(self, path: Path, *, ask: bool = False):
        self.path, self.ask = path, ask
        text = path.read_text(encoding="utf-8") if path.exists() else ""
        lines = text[: text.rfind("\n") + 1].splitlines()  # the computer may go off within a line
        head, *answers = map(json.loads, lines or [json.dumps(made_with())])
        self.made_with: dict = head
        self.kept: dict[str, dict] = {a["question"]: a for a in answers}
        self.used: set[str] = set()
        self.seconds = 0.0  # what the model took for the answers used so far
        self.broke_off = 0  # how many of them had no end
        self._writing = threading.Lock()  # two questions may be asked side by side

    def __enter__(self) -> RecordedModel:
        if self.ask and self.made_with != made_with():
            raise SystemExit(f"{self.path.name} is from {self.made_with}, not from {made_with()}: use another file")
        if self.ask:
            self._save()
        self._real = llm_client._real_ollama
        self._patches = [
            mock.patch.object(llm_client, "_real_ollama", self._answer),
            mock.patch.multiple(settings, LLM_MODEL_LOCAL=self.made_with["model"], **_AS_IN_THE_PRODUCT),
        ]
        for p in self._patches:
            p.start()
        return self

    def __exit__(self, *_exc: object) -> None:
        for p in reversed(self._patches):
            p.stop()
        if self.ask:
            self._save()

    def _answer(self, system: str, user: str, model: str, intent: str) -> llm_client.LLMResponse:
        question = _question(system, user, intent)
        if question not in self.kept:
            if not self.ask:
                raise NotRecorded(intent)
            started = time.monotonic()
            try:
                reply = self._real(system, user, model, intent)
                said = {"tokens": [reply.prompt_tokens, reply.completion_tokens], "text": reply.text}
            except llm_client.LocalContextExceeded as e:  # an answer too, and it cost time
                said = {"broke_off": str(e)}
            seconds = round(time.monotonic() - started, 2)
            with self._writing, self.path.open("a", encoding="utf-8", newline="\n") as behind_the_others:
                self.kept[question] = {"question": question, "intent": intent, "seconds": seconds, **said}
                behind_the_others.write(_line(self.kept[question]))
        answer = self.kept[question]
        self.used.add(question)
        self.seconds += answer["seconds"]
        if "broke_off" in answer:
            self.broke_off += 1
            raise llm_client.LocalContextExceeded(answer["broke_off"])
        prompt, written = answer["tokens"]
        return llm_client.LLMResponse(
            text=answer["text"],
            model=model,
            prompt_tokens=prompt,
            completion_tokens=written,
            latency_ms=round(1000 * answer["seconds"]),
        )

    def _save(self) -> None:
        """All of them in order, and never half of them: they took the model more than an hour."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        new = self.path.with_suffix(".new")
        lines = [self.made_with, *(self.kept[q] for q in sorted(self.kept))]
        new.write_text("".join(map(_line, lines)), encoding="utf-8", newline="\n")
        os.replace(new, self.path)

    def forget_the_unused(self) -> int:
        """After an exam: the answers no question led to any more."""
        old = len(self.kept) - len(self.used)
        self.kept = {q: a for q, a in self.kept.items() if q in self.used}
        self._save()
        return old
