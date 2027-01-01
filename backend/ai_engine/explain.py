"""Plain-language explanation of a TIPO notice for an unrepresented applicant.

Division of labour — the same one the citation wall uses, one level stricter:

* Rules read the notice first (``notice_text``): its objections, the claims and the
  article of each, the claims it has nothing against, the response period. The page
  shows these whether or not a model answers. Then they count: a claim that is neither
  objected to nor said to be fine was not read, and the page says which (``unread_claims``).
* The model is given one objection at a time, and one point at a time where the
  examiner takes the claims one by one, with its sentences numbered. It writes a short
  plain sentence or two and gives the NUMBER of the sentence each one explains. A long
  notice is therefore a series of short questions, never one that does not fit.
* The original shown under a plain sentence is cut out of the notice at that number. The
  model never copies a passage, so it cannot misquote one, and it is done sooner: half of
  what it used to write was the copy.
* Code (``source_check``) checks, inside that same part of the notice, that the claims, the
  article, the documents and the figures the sentence talks about are really
  there, that it does not tell the applicant everything is fine where the
  notice objects, and that "not new" and "too easy to think of" are said only
  under the article they belong to. Which claims a sentence stands under is taken
  from the rules, not from the model.
* The model then reads each surviving sentence a second time, with nothing but
  the paragraph it explains: it writes down what the paragraph says about the same
  things and compares (``second_reading``). This can only take a sentence away.
* If a claim is left without a sentence, the model is told what was wrong and
  asked once more for that claim. The new answer goes through the same checks.
* When every objection has been explained, the examiner's comparison with the cited
  documents is sorted into a table, point by point (``compare``).

A statement that fails any check is removed and reported (``removed``), never
rewritten by code. (Two things are cut off: ``source_check._without_wrong_ending`` and ``_SAYS_NOTHING_RE``.) An
objection nobody explained is pointed out (``uncovered``), and a model that did not
answer is never replaced by a canned sentence (``unanswered``).

What the code's check does NOT prove: that the plain sentence is a good
explanation. It proves the sentence is about a passage that exists and names no
claim, article, document or figure that is not in it, and it finds what is told of the wrong
document when the two share a word (``turned_round``). ``eval_source_check.py``
attacks it and counts what gets through: a wrong reading that names no wrong fact
does. That is what the second reading is for, and ``eval_second_reader.py`` counts
what it catches. It is a model too, so it can miss, and it is not a person.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterator
from functools import partial
from threading import Lock

from backend.ai_engine import (
    compare,
    injection_guard,
    llm_client,
    notice_text,
    oa_analyzer,
    source_check,
    tw_notice,
)
from backend.ai_engine.notice_text import NoticeIndex, ObjectionText, Part, Span
from backend.ai_engine.prompt_loader import load_prompt, render_system
from backend.shared import time_budget
from backend.shared.config import settings
from backend.shared.models import (
    Objection,
    PlainExplanation,
    PlainIssue,
    RemovedStatement,
    Uncovered,
)

logger = logging.getLogger("patentmind.ai_engine.explain")

_EXPLAIN_SYSTEM = render_system("explain_oa")
_SECOND_READ_SYSTEM = render_system("second_read")

_MAX_ISSUES = 20


def check_issue(
    raw: object, index: NoticeIndex, part: Part | None = None, at: Span | None = None
) -> tuple[PlainIssue | None, str | None]:
    """``source_check.check`` with the sentence in the form the page gets it."""
    checked, reason = source_check.check(raw, index, part, at)
    return PlainIssue(**checked._asdict()) if checked else None, reason


# What the second reader can say against a sentence, and the reason the page gives for removing it.
SECOND_READER_REMOVES = {"wrong_reason": "wrong_reason", "turned": "turned_round", "added": "added_facts"}


def second_reading(paragraph: str, plain: str, security_level: str = "confidential") -> tuple[str | None, dict]:
    """``ok``, ``wrong_reason``, ``turned`` or ``added``; None when no usable answer came back.

    The same model with another job: it is not told what the first answer was
    based on, sees one paragraph and one sentence, and writes nothing that is
    shown. It has to put down what the paragraph says about the same things before
    it judges: asked for the verdict alone, it let two sentences in three pass that
    named the right documents the wrong way round."""
    resp = oa_analyzer._guarded_chat(
        system=_SECOND_READ_SYSTEM,
        user=f"原文：\n{oa_analyzer._wrap_untrusted(paragraph.strip())}\n\n白話：\n{plain}",
        intent="second_read",
        security_level=security_level,
    )
    verdict = oa_analyzer._safe_json(resp.text).get("verdict")
    return (verdict if verdict in ("ok", *SECOND_READER_REMOVES) else None), oa_analyzer._usage_dict(resp)


def _facts(text: str, objections: list[ObjectionText]) -> PlainExplanation:
    """What rules read off the notice: all the page needs before any model answers."""
    printed = tw_notice.printed_period(text)
    raised = []
    for o in objections:
        documents, why, gap = compare.combination(o)
        raised.append(
            Objection(
                claims=sorted(o.claims),
                laws=list(o.laws),
                grounds=list(o.grounds),
                text=o.text,
                combined=documents,
                why_combined=why[:20],
                reason_gap=gap,
            )
        )
    challenged = set().union(*(o.claims for o in objections))
    cleared = set(notice_text.cleared_claims(text, objections))
    # The sum has to come out: a claim that nobody mentions looks like one without a problem.
    total = notice_text.total_claims(text)
    if total and max(challenged | cleared, default=0) > total:
        total = None
    return PlainExplanation(
        notice_type=tw_notice.notice_type(text),
        final_notice=tw_notice.is_final(text),
        total_claims=total,
        challenged_claims=sorted(challenged),
        unchallenged_claims=sorted(cleared),
        unread_claims=sorted(set(range(1, (total or 0) + 1)) - challenged - cleared),
        objections=raised,
        period_quote=notice_text.period_quote(text),
        stated_months=printed.months if printed else None,
        stated_days=printed.days if printed else None,
    )


# ---------------------------------------------------------------------------
# Asking the model
# ---------------------------------------------------------------------------

_WORDING = load_prompt("explain_oa")
_REQUEST = "請依規則輸出 JSON。"
# No answer: the model is not running, ran out of memory, or there is no time left.
_NO_ANSWER = (llm_client.LocalModelError, time_budget.BudgetExhausted)


def _left_out(objected: frozenset[int], said: list[PlainIssue]) -> frozenset[int] | None:
    """The claims of an objection that no sentence speaks about; None if there are
    none. An empty set is the objection itself, where it names no claim."""
    left = objected.difference(*(i.claims for i in said))
    return left if left or not said else None


def _named(claims: frozenset[int]) -> str:
    return f"請求項 {'、'.join(map(str, sorted(claims)))}" if claims else "這一段"


def _ask_again(refused: list[RemovedStatement], left: frozenset[int], paragraph: str) -> str:
    """The second request: what was wrong with the first answer, and what is missing."""
    what = _named(left)
    if not refused:
        return _WORDING["again_left_out"].format(left=what).strip()
    because = dict(_WORDING["refused_because"])
    meant = [name for name in source_check.given_reasons(paragraph) if name in because]
    if len(meant) == 1:
        because["wrong_reason"] = because[meant[0]]
    lines = []
    for n, r in enumerate(refused, 1):
        words = source_check.meant_instead(r.plain, paragraph) if r.reason == "turned_round" else ""
        lines.append(f"{n}. {r.plain}" + (f"（{words}）" if words else ""))
    # The sentences are the model's words about an untrusted text, so untrusted too.
    said = oa_analyzer._wrap_untrusted("\n".join(lines))
    reasons = "\n".join(f"{n}. {because[r.reason]}" for n, r in enumerate(refused, 1))
    return _WORDING["again"].format(refused=f"{said}\n原因：\n{reasons}", left=what).strip()


# What came of a question: the sentences for the page, and those that were refused.
Said = tuple[list[PlainIssue], list[RemovedStatement]]


class _Reading:
    """One notice on its way through the model: how it is asked, and what that has cost.
    Two parts of a notice may be asked at the same time."""

    def __init__(self, text: str, security_level: str):
        self.index = NoticeIndex(text)
        self.security_level = security_level
        self.second_reader = settings.EXPLAIN_SECOND_READER and settings.LLM_MODE != "mock"
        self.unread = False  # a sentence is shown without a second reading (the model did not answer)
        self.usage: dict[str, int] = {"prompt_tokens": 0, "completion_tokens": 0}
        self.model = ""
        self._counting = Lock()

    def pay(self, spent: dict) -> None:
        with self._counting:
            self.usage = {k: self.usage.get(k, 0) + spent.get(k, 0) for k in {*self.usage, *spent}}

    def _ask(self, what: str, span: Span, request: str, heading: str = "") -> list[tuple[object, Span | None]]:
        """What the model says about ``span``, each with the sentence it points at."""
        sentences = notice_text.sentences(self.index.text, span)
        passage = notice_text.numbered([notice_text.joined(self.index.text[slice(*s)]) for s in sentences], heading)
        resp = oa_analyzer._guarded_chat(
            system=_EXPLAIN_SYSTEM,
            user=f"{what}：\n{oa_analyzer._wrap_untrusted(passage)}\n\n{request}",
            intent="explain_oa",
            # Invariant #7: an unpublished invention never leaves for a cloud model.
            security_level=self.security_level,
        )
        self.model = resp.model
        self.pay(oa_analyzer._usage_dict(resp))
        said = oa_analyzer._safe_json(resp.text).get("issues")
        return [(raw, _pointed_at(raw, sentences)) for raw in said[:_MAX_ISSUES]] if isinstance(said, list) else []

    def check(
        self, raw: object, part: Part | None = None, at: Span | None = None
    ) -> tuple[PlainIssue | None, str | None]:
        """The code's check, then the second reading."""
        issue, reason = check_issue(raw, self.index, part, at)
        if issue is None or not self.second_reader:
            return issue, reason
        at = at or self.index.locate(issue.quote)
        paragraph = part.text if part else notice_text.paragraph_around(self.index.text, *at)
        try:
            verdict, spent = second_reading(paragraph, issue.plain, self.security_level)
            self.pay(spent)
        except _NO_ANSWER:
            verdict = None  # better the checked sentence than none
        if verdict in SECOND_READER_REMOVES:
            return None, SECOND_READER_REMOVES[verdict]
        if verdict is None:  # never set back: another part is being read at the same time
            self.unread = True
        return issue, None

    def read_part(self, n: int, part: Part, alone: bool) -> Said:
        """One question about a part of objection ``n``, and a second one for the claims
        whose sentence was refused or never came. ``alone``: it is all of the objection."""
        said: list[PlainIssue] = []
        refused: list[RemovedStatement] = []
        request, left = _REQUEST if alone else _WORDING["only"].format(claims=_named(part.claims)).strip(), part.claims
        for again in (False, True):
            now = []
            try:
                for raw, at in self._ask("通知函的其中一段", part.span, request, part.heading):
                    issue, reason = self.check(raw, part, at)
                    if issue is None:
                        now.append(_removed(raw, reason))
                    elif not (again and left and left.isdisjoint(issue.claims)):
                        said = _with(issue, said)
            except injection_guard.InjectionDetected:
                # Q11 fail-closed: nothing the model said about this paragraph is used.
                said, refused, left = [], [_injected(self)], part.claims
                break
            except _NO_ANSWER:
                if not again:
                    raise
                break
            # At temperature 0 it may well say the same thing twice.
            refused += [r for r in now if r.plain not in {x.plain for x in refused}]
            left = _left_out(part.claims, said)
            if left is None:
                break
            request = _ask_again(now, left, part.text)
        for item in (*said, *refused):
            item.objection = n
        for item in refused:
            item.replaced = left is None
        return said, refused

    def read_whole(self) -> Said:
        """A notice in which the rules find no objection: whatever the model points
        at still has to pass the check. It is not asked twice; there may be nothing."""
        try:
            return self.sort(self._ask("通知函全文", (0, len(self.index.text)), _REQUEST))
        except injection_guard.InjectionDetected:
            return [], [_injected(self)]

    def sort(self, statements: list[tuple[object, Span | None]], *, injected: bool = False) -> Said:
        said, refused = [], []
        for raw, at in statements:
            issue, reason = self.check(raw, at=at)
            if issue is not None:
                said.append(issue)
            else:
                refused.append(_removed(raw, reason, injected))
        return said, refused


def _with(issue: PlainIssue, said: list[PlainIssue]) -> list[PlainIssue]:
    """No sentence twice about the same claims: a model may write one again a few lines further on."""
    about, same = {*issue.claims}, [s for s in said if s.plain == issue.plain]
    if any(about <= {*s.claims} for s in same):
        return said
    return [s for s in said if s not in same or not about >= {*s.claims}] + [issue]


def _pointed_at(raw: object, sentences: list[Span]) -> Span | None:
    """The sentence whose number the model gave; None if there is no such number. Where there
    is only one sentence, it can mean no other."""
    if len(sentences) == 1:
        return sentences[0]
    n = raw.get("sentence") if isinstance(raw, dict) else None
    return sentences[n - 1] if type(n) is int and 0 < n <= len(sentences) else None


def _injected(reading: _Reading) -> RemovedStatement:
    reading.model = reading.model or "blocked"
    return RemovedStatement(plain="—", reason="prompt_injection")


def _removed(raw: object, reason: str | None, injected: bool = False) -> RemovedStatement:
    said = str(raw.get("plain") or "") if isinstance(raw, dict) else ""
    return RemovedStatement(
        plain=said.strip()[:source_check.MAX_PLAIN_CHARS] or "—", reason=reason or "empty", demo_injected=injected
    )


class Explainer:
    """One notice on its way to an explanation: ``so_far`` is the answer as it stands,
    ``questions`` what is left to ask the model. Who asks the questions decides when."""

    def __init__(
        self,
        oa_text: str,
        security_level: str = "confidential",
        *,
        extra_issues: list[dict] | None = None,
        tables: bool = True,
    ):
        """``oa_text`` is redacted by the gateway. Reads what rules can read, no model.

        ``extra_issues``: red-team demo only — fabricated statements appended after
        the model answered and BEFORE the check, so what the audience sees refuse
        them is the production check. ``tables=False``: the sentences only.
        """
        self.objections = notice_text.objections_in(oa_text)
        self._facts = _facts(oa_text, self.objections)
        self._reading = _Reading(oa_text, security_level)
        self._points = compare.points(self.objections, self._reading.index) if tables else []
        self._tables = [p.table([], asked=False) for p in self._points]
        self._extra = extra_issues or []
        self._parts = [(n, part) for n, o in enumerate(self.objections) for part in o.parts]
        # One after the other in the order of the notice, whichever was answered first. What
        # belongs to no objection comes last.
        self._said: list[Said | None] = [None] * len(self._parts)
        self._rest: list[Said] = []
        self._unanswered: set[int] = set()
        self._silent = False  # the model does not answer: no use asking on

    def questions(self) -> Iterator[Callable[[], None]]:
        """One objection (or part of it) after the other, then what the examiner compares.
        Each is asked by calling it. They do not need each other's answers. The line holds the
        next one ready, so a question looks once more whether the model has fallen silent."""
        for at in range(len(self._parts)):
            if not self._silent:
                yield partial(self._ask_about, at)
        if self._extra or not self.objections:
            yield self._ask_about_the_rest
        for at in range(len(self._points)):
            if not self._silent:
                yield partial(self._ask_for_table, at)

    def _ask_about(self, at: int) -> None:
        if self._silent:
            return
        n, part = self._parts[at]
        try:
            self._said[at] = self._reading.read_part(n, part, alone=len(self.objections[n].parts) == 1)
        except llm_client.LocalContextExceeded as e:  # this one is too long; the next may not be
            logger.warning("objection %d of %d does not fit: %s", n + 1, len(self.objections), e)
            self._unanswered.add(n)
            self._said[at] = [], []
        except _NO_ANSWER as e:
            logger.error("no answer from objection %d of %d on: %s", n + 1, len(self.objections), e)
            self._silent = True

    def _ask_about_the_rest(self) -> None:
        if not self.objections:
            try:
                self._rest.append(self._reading.read_whole())
            except _NO_ANSWER as e:
                logger.error("no answer: %s", e)
                self._unanswered.add(0)
        self._rest.append(self._reading.sort([(raw, None) for raw in self._extra], injected=True))

    def _ask_for_table(self, at: int) -> None:
        if self._silent:
            return
        try:
            self._tables[at], spent = compare.ask(self._points[at], self._reading.security_level)
        except _NO_ANSWER as e:  # the sentences stand; the page says what is missing
            logger.warning("no table for point %d of %d: %s", at + 1, len(self._points), e)
            return
        self._reading.pay(spent)

    def so_far(self) -> tuple[PlainExplanation, dict]:
        """The explanation as it stands, and what it has cost."""
        reading, uncovered = self._reading, []
        answers = list(self._said)
        issues = [i for said in (*answers, *self._rest) if said for i in said[0]]
        open_ = [n for (n, _part), said in zip(self._parts, answers, strict=True) if said is None]
        asked = len(self.objections) if self._silent or not open_ else open_[0]
        for n, o in enumerate(self.objections[:asked]):
            left = _left_out(o.claims, [i for i in issues if i.objection == n])
            if left is not None:
                uncovered.append(Uncovered(objection=n, claims=[] if left == o.claims else sorted(left)))
        explanation = self._facts.model_copy(
            update={
                "asked": asked,
                "issues": issues,
                "removed": [r for said in (*answers, *self._rest) if said for r in said[1]],
                "uncovered": uncovered,
                "tables": list(self._tables),
                "unanswered": len(self._unanswered.union(open_ if self._silent else ())),
                "model_used": reading.model or "none",
                # Said on the page only if it is true of every sentence shown.
                "read_twice": bool(issues) and reading.second_reader and not reading.unread,
            }
        )
        return explanation, {
            "usage": reading.usage,
            "model_used": explanation.model_used,
            # Nothing usable came back: a fallback, not an answer — never cached.
            "output_unparseable": not issues,
        }


def explain_steps(
    oa_text: str,
    security_level: str = "confidential",
    *,
    extra_issues: list[dict] | None = None,
) -> Iterator[tuple[PlainExplanation, dict]]:
    """What rules read at once, then the explanation as it stands after every question
    to the model. The last one is the answer."""
    work = Explainer(oa_text, security_level, extra_issues=extra_issues)
    yield work.so_far()
    for ask in work.questions():
        ask()
        yield work.so_far()


def explain_oa(
    oa_text: str,
    security_level: str = "confidential",
    *,
    extra_issues: list[dict] | None = None,
) -> tuple[PlainExplanation, dict]:
    """The finished explanation; ``explain_steps`` without the steps."""
    *_, last = explain_steps(oa_text, security_level, extra_issues=extra_issues)
    return last
