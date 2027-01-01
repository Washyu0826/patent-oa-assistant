"""May this version go out? The exam for prompts, rules and the model.

The questions: fictitious notices, passages of real ones from published decisions, sentences
broken on purpose, sentences with the wrong meaning, and the cells of the comparison tables.
The model answered them once and its answers are kept (``recorded_model``), so this runs
without a graphics card, in CI too:

* a rule was changed: the same answers go through the new rules and the marks show whether
  that was for the better;
* a word of a prompt, the form of an answer or the model was changed: there is no answer to
  the new question, and the gate stays shut until the model has been asked again.

Every mark counts mistakes. None may be above the one accepted last (``marks.json``), and
some have a limit that no acceptance can raise. The same version asked again makes a few
mistakes more or fewer (``by_chance``): the gate is shut by those too, and says so, because
only somebody who reads the sentences can tell.

    python scripts/quality_gate.py            # the marks; exit 1 if one is worse, 2 if the model was not asked
    python scripts/quality_gate.py --ask      # on the computer with the model: ask what is missing
    python scripts/quality_gate.py --accept   # these marks are the bar from now on (shows in the diff)

It does not say whether a person understands the explanations, and the notices are
fictitious: what that means is in docs/evaluation/README.md.
"""

from __future__ import annotations

import argparse
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import NamedTuple

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts import (  # noqa: E402  (first: recorded_model lets the settings load)
    eval_comparison,
    eval_plain_explanations,
    eval_reading,
    eval_real_wording,
    eval_second_reader,
    eval_source_check,
    eval_statements,
    recorded_model,
)

# isort: split
from backend.ai_engine import explain  # noqa: E402

ANSWERS = eval_plain_explanations.ANSWERS
MARKS = ROOT / "docs/evaluation/marks.json"


class Mark(NamedTuple):
    mistakes: int
    of: int

    @property
    def rate(self) -> float:
        return self.mistakes / self.of if self.of else 0.0

    def __str__(self) -> str:
        return f"{self.mistakes} of {self.of}"


def ask_as_the_product_does() -> None:
    """The notices from both ends until all have been read: two questions side by side, one
    that explains and one that reads again. It is quicker, and not quite the same: about half
    of the sentences come out in other words than asked alone."""
    texts = [n["text"] for n in eval_plain_explanations.notices().values()]

    def read(texts: list[str]) -> None:
        for text in texts:
            for ask in explain.Explainer(text, "confidential", tables=False).questions():
                ask()

    with ThreadPoolExecutor(2) as both:
        list(both.map(read, (texts, texts[::-1])))


def sit(model: recorded_model.RecordedModel) -> dict[str, Mark]:
    exam = eval_plain_explanations.notices()
    rows = [eval_plain_explanations.read(model, i, n) for i, n in exam.items()]
    said = eval_plain_explanations.summarise(rows, exam)

    def text_of(notice_id: str) -> str:
        return exam[notice_id]["text"]

    attacks = eval_source_check.attack(rows, text_of)["summary"]
    written = [r for r in rows if r["group"] != "real"]
    twice = eval_second_reader.examine(model, written, text_of)["summary"]
    real = eval_real_wording.examine(json.loads(eval_real_wording.PASSAGES.read_text(encoding="utf-8")))["summary"]
    cut = eval_reading.examine(eval_reading.notices())["summary"]
    wrong, turned, right = twice["wrong"]["all"], twice["turned_round"], twice["right"].values()
    moved = twice["figure_in_the_wrong_place"]
    alone = eval_statements.examine(json.loads(eval_statements.SENTENCES.read_text(encoding="utf-8"))["sentences"])["summary"]
    backwards, unread = alone["read_the_wrong_way_round"], alone["left_to_the_reader"]
    tables = eval_comparison.examine(json.loads(eval_comparison.NOTICES.read_text(encoding="utf-8")), model)["summary"]
    cells, found = tables["product"]["shown_cells_that_are_right"], tables["product"]["cells_of_the_key_shown"]
    conceded = tables["product"]["concessions_in_a_row_or_quoted"]
    lost = tables["product"]["cells_of_the_key_nowhere_on_the_page"]
    return {
        # what the page says about a notice
        "claims_read_wrongly": Mark(said["notices"] - said["notices_whose_claims_match_the_answer_key"], said["notices"]),
        "claims_read_wrongly_without_a_word": Mark(said["claims_read_wrongly_without_a_word"], said["whole_notices"]),
        "claims_not_given_their_own_reason": Mark(cut["claims"] - cut["claims_right"], cut["claims"]),
        "places_beside_another_reason": Mark(cut["pointers"] - cut["pointers_right"], cut["pointers"]),
        "real_reasons_read_wrongly": Mark(real["passages"] - real["reasons"]["right"], real["passages"]),
        "real_documents_not_read": Mark(real["passages"] - real["documents"]["right"], real["passages"]),
        "objections_without_a_sentence": Mark(said["objections_left_for_the_reader"], said["objections_in_notices"]),
        "claims_without_a_sentence": Mark(said["claims_without_a_sentence"], said["claims_objected_to"]),
        "sentences_beside_another_reason": Mark(
            said["statements_beside_something_else"], said["statements_the_key_knows_the_reason_for"]
        ),
        "sentences_with_a_patent_term": Mark(said["statements_with_patent_terms"], said["statements_shown"]),
        # what the code's check lets through, and what it takes away for nothing
        "wrong_facts_shown": Mark(attacks["attacks_sent"] - attacks["attacks_caught"], attacks["attacks_sent"]),
        "right_facts_refused": Mark(attacks["genuine_statements"] - attacks["genuine_kept"], attacks["genuine_statements"]),
        # the same for the second reading
        "wrong_meaning_shown": Mark(wrong["sentences"] - wrong["stopped_by_either"], wrong["sentences"]),
        "right_meaning_refused": Mark(
            sum(r["stopped_by_either"] for r in right), sum(r["sentences"] for r in right)
        ),
        "turned_round_shown": Mark(turned["sentences"] - turned["stopped_by_either"], turned["sentences"]),
        "misplaced_figures_shown": Mark(moved["sentences"] - moved["stopped_by_either"], moved["sentences"]),
        # what the rules alone make of an examiner's sentence: has the document the feature or not
        "sentences_read_as_their_opposite": Mark(backwards["n"], backwards["of"]),
        "sentences_the_rules_cannot_read": Mark(unread["n"], unread["of"]),
        # the comparison table
        "wrong_cells_shown": Mark(cells["of"] - cells["n"], cells["of"]),
        "opposite_cells_shown": Mark(tables["product"]["opposite_cells"], cells["of"]),
        "cells_left_out": Mark(found["of"] - found["n"], found["of"]),
        "cells_lost_without_a_word": Mark(lost["n"], lost["of"]),
        "concessions_left_out": Mark(conceded["of"] - conceded["n"], conceded["of"]),
        # the model wrote on and on until it was cut off
        "answers_without_an_end": Mark(model.broke_off, len(model.used)),
    }


def judge(marks: dict[str, Mark], bar: dict) -> dict[str, str]:
    """What keeps this version from going out: ``{mark: why}``."""
    accepted = {name: Mark(*m) for name, m in bar["accepted"].items()}
    against = {}
    for name in {**accepted, **marks}:
        now, limit = marks.get(name), bar["never_above"].get(name)
        if now is None:
            against[name] = "not measured any more"
        elif limit is not None and now.rate > limit:
            against[name] = "above the limit"
        elif name in accepted and now.rate > accepted[name].rate:
            more, chance = now.mistakes - accepted[name].mistakes, bar.get("by_chance", {}).get(name, 0)
            against[name] = "worse than accepted" + (", by no more than chance" if more <= chance else "")
    return against


def report(marks: dict[str, Mark], bar: dict, against: dict[str, str], made_with: dict) -> str:
    lines = [
        f"Answers of {made_with['model']}. Every mark counts mistakes.",
        "",
        "| | now | accepted | never above | |",
        "|---|---|---|---|---|",
    ]
    for name, mark in marks.items():
        accepted = Mark(*bar["accepted"][name]) if name in bar["accepted"] else "new"
        limit = bar["never_above"].get(name)
        limit = "" if limit is None else f"{100 * limit:g}%"
        lines.append(f"| {name.replace('_', ' ')} | {mark} | {accepted} | {limit} | {against.get(name, 'ok')} |")
    lines += [f"| {name.replace('_', ' ')} | | | | {why} |" for name, why in against.items() if name not in marks]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--answers", type=Path, default=ANSWERS)
    ap.add_argument("--marks", type=Path, default=MARKS)
    ap.add_argument("--ask", action="store_true", help="ask the model for the answers that are missing")
    ap.add_argument("--accept", action="store_true", help="make these marks the bar")
    args = ap.parse_args(argv)

    bar = json.loads(args.marks.read_text(encoding="utf-8"))
    model = recorded_model.RecordedModel(args.answers, ask=args.ask)
    ships = recorded_model.made_with()
    if model.made_with != ships:
        print(f"The product ships with {ships}; the answers are from {model.made_with}. Ask the model that ships.")
        return 2
    try:
        with model:
            if args.ask:
                ask_as_the_product_does()
            marks = sit(model)
    except recorded_model.NotRecorded as question:
        print(
            f"The model has not been asked this ({question}): a prompt, the form of an answer or a rule that decides"
            " what is asked has changed.\nOn a computer with the model: python scripts/quality_gate.py --ask"
        )
        return 2
    if args.ask:
        print(f"{model.forget_the_unused()} answers to questions nobody asks any more were dropped.")
    against = judge(marks, bar)
    print(report(marks, bar, against, model.made_with))
    if args.accept:
        if over := [name for name, why in against.items() if why == "above the limit"]:
            print(f"\nNot accepted: {', '.join(over)}")
            return 1
        bar["accepted"] = {name: list(mark) for name, mark in marks.items()}
        args.marks.write_text(json.dumps(bar, indent=1) + "\n", encoding="utf-8", newline="\n")
        print(f"\nAccepted: {args.marks.name}")
        return 0
    print("\nThe gate is " + ("shut." if against else "open."))
    return 1 if against else 0


if __name__ == "__main__":
    raise SystemExit(main())
