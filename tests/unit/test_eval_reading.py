"""The rules read every long notice of the exam as its answer key does (scripts/eval_reading.py).

The keys were written by whoever wrote the notices, before the rules saw them. How the rules
did on notices nobody had tuned them on is in docs/evaluation/README.md: worse than here.
"""

from __future__ import annotations

import json

import pytest

from backend.ai_engine import notice_text
from scripts import eval_reading
from scripts.eval_plain_explanations import ROOT, UNSEEN

NOTICES = {n["id"]: n for n in eval_reading.notices()}


@pytest.mark.parametrize("notice", NOTICES.values(), ids=NOTICES)
def test_every_claim_is_read_under_its_reason_and_explained_from_its_own_sentences(notice):
    row = eval_reading.read(notice)
    assert row["as_the_key"], row["errors"]
    assert row["claims_right"] == row["claims"] > 0, row["errors"]


def test_ten_notices_outside_the_exam_are_read_no_worse_than_when_their_mistakes_were_opened():
    """The docs have the first look: 103 of 122 claims, counted before anybody opened the mistakes.
    What they taught was put into the rules after that, so what is counted here measures nothing
    new: it may only not go back."""
    batch = json.loads((ROOT / "docs/evaluation/unseen_notices_2027-01-01.json").read_text(encoding="utf-8"))["batches"][-1]
    now = eval_reading.examine(eval_reading.unseen(UNSEEN))["summary"]
    assert not {n["id"] for n in eval_reading.unseen(UNSEEN)} & set(NOTICES)
    first = batch["rules"]
    assert (batch["notices"], first["cut_to_their_own_reason"], first["claims_in_the_key"]) == (10, 103, 122)
    assert (now["notices"], now["claims"]) == (10, 122)
    assert now["as_the_key"] == 10 and now["claims_right"] >= 116


def _as_in_a_pdf(text: str, width: int) -> str:
    """Lines of one width, in full-width characters. No line opens with a full stop or a comma."""
    out = []
    for line in text.split("\n"):
        row = ""
        for c in line:
            if notice_text._width(row + c) > width and c not in "，。、；：）」』】〕,.;:)":
                out.append(row)
                row = ""
            row += c
        out.append(row)
    return "\n".join(out)


@pytest.mark.parametrize("width", [30, 36])
def test_a_notice_reads_the_same_when_it_is_copied_out_of_a_pdf(width):
    """Most of ours have a line for every paragraph. A notice that somebody pastes has the lines of the
    printed page, and the next one often begins with 「請求項 1」 in the middle of a sentence."""

    def reading(text):
        return [(o.claims, o.grounds, [(p.claims, notice_text.fold(p.body)) for p in o.parts]) for o in notice_text.objections_in(text)]

    ours = {i: n["text"] for i, n in NOTICES.items() if len(n["text"]) > 40 * n["text"].count("\n")}
    assert len(ours) >= 20  # the others have lines of one width from the start
    read = {i: (reading(text), reading(_as_in_a_pdf(text, width))) for i, text in ours.items()}
    assert [i for i, (a, b) in read.items() if [x[:2] for x in a] != [x[:2] for x in b]] == []
    assert sum(a != b for a, b in read.values()) <= 2


def test_the_measure_sees_a_notice_that_is_not_cut_claim_by_claim(monkeypatch):
    """What the product did before: the whole objection for every one of its claims."""
    whole = notice_text.objections_in

    def _uncut(text):
        return [
            notice_text.ObjectionText(
                o.span, o.text, o.claims, o.laws, o.grounds, (notice_text.Part(o.span, o.claims, o.text),)
            )
            for o in whole(text)
        ]

    monkeypatch.setattr(notice_text, "objections_in", _uncut)
    summary = eval_reading.examine(list(NOTICES.values()))["summary"]
    assert summary["pointers_right"] < summary["pointers"] / 2


def test_the_measure_sees_a_claim_under_another_reason(monkeypatch):
    notice = next(n for n in NOTICES.values() if len(n["objections"]) > 2)
    whole = notice_text.objections_in
    monkeypatch.setattr(notice_text, "objections_in", lambda text: whole(text)[1:])
    row = eval_reading.read(notice)
    assert not row["as_the_key"] and row["claims_right"] < row["claims"]
