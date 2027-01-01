"""The exam that prompts, rules and the model have to pass (scripts/quality_gate.py).

The last test is the gate itself: it goes red when a prompt was changed and the model has
not been asked again, or when a mark is worse than the one accepted last. The others see to
it that the gate can go red, with a stand-in for the model and a small exam.
"""

from __future__ import annotations

import json

import pytest

from backend.ai_engine import explain, llm_client, source_check, statements
from backend.shared.config import settings
from scripts import eval_comparison, eval_plain_explanations, quality_gate, recorded_model
from scripts.quality_gate import Mark
from scripts.recorded_model import NotRecorded, RecordedModel

NOTICE = """說明：
(一) 本案請求項 1 有不符專利法第 22 條第 2 項之情形。引證一（TW209960021）已揭露夾具；依引證一即可輕易完成請求項 1 之發明，不具進步性。
"""


@pytest.fixture()
def asked(monkeypatch):
    """A model that answers by the rules' stand-in and calls every second reading right."""
    questions = []

    def _model(system, user, model, intent):
        questions.append(intent)
        if intent == "second_read":
            text = '{"verdict": "ok"}'
        else:
            text = llm_client.MockLLM().chat(system, user, intent, model).text
        return llm_client.LLMResponse(text=text, model=model, prompt_tokens=9, completion_tokens=4, latency_ms=1)

    monkeypatch.setattr(llm_client, "_real_ollama", _model)
    return questions


@pytest.fixture()
def exam(asked, monkeypatch, tmp_path):
    """A small exam that has been sat and accepted; ``run(*flags)`` is the gate."""
    whole = eval_plain_explanations.notices()
    few = {i: whole[i] for i in ("CASE-DEMO-001", "CASE-DEMO-005", "hairdryer-silencer")}
    monkeypatch.setattr(eval_plain_explanations, "notices", lambda: few)
    tables = json.loads(eval_comparison.NOTICES.read_text(encoding="utf-8"))[:1]
    (tmp_path / "notices.json").write_text(json.dumps(tables, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(eval_comparison, "NOTICES", tmp_path / "notices.json")
    marks = tmp_path / "marks.json"
    marks.write_text('{"never_above": {"wrong_facts_shown": 0}, "accepted": {}}', encoding="utf-8")

    def run(*flags: str) -> int:
        return quality_gate.main(["--answers", str(tmp_path / "answers.jsonl"), "--marks", str(marks), *flags])

    assert run("--ask", "--accept") == 0
    asked.clear()
    return run


def test_the_answers_are_kept_so_the_exam_needs_no_model(exam, asked, capsys):
    assert exam() == 0
    assert asked == []
    assert "The gate is open." in capsys.readouterr().out


def test_one_changed_word_in_a_prompt_and_the_model_has_to_be_asked_again(exam, asked, monkeypatch, capsys):
    monkeypatch.setattr(explain, "_EXPLAIN_SYSTEM", explain._EXPLAIN_SYSTEM.replace("70 字內", "90 字內"))
    assert exam() == 2
    assert "quality_gate.py --ask" in capsys.readouterr().out
    assert exam("--ask") == 0
    assert set(asked) == {"explain_oa"}  # the other answers still count
    assert exam() == 0


def test_a_rule_that_lets_wrong_facts_through_shuts_the_gate(exam, monkeypatch, capsys):
    monkeypatch.setattr(source_check, "_refused", lambda *_a: None)
    assert exam() == 1
    assert "wrong facts shown" in capsys.readouterr().out
    assert exam("--accept") == 1  # and nobody can accept it
    monkeypatch.undo()


def test_a_rule_that_reads_a_denial_as_a_yes_shuts_the_gate(exam, monkeypatch, capsys):
    monkeypatch.setattr(statements, "a_no_is_left", lambda *_a: False)
    assert exam() == 1
    assert "sentences read as their opposite" in capsys.readouterr().out


def test_the_model_that_ships_is_the_one_that_was_examined(exam, monkeypatch, capsys):
    monkeypatch.setattr(settings, "LLM_MODEL_LOCAL", "another:7b")
    assert exam() == 2
    assert "another:7b" in capsys.readouterr().out


def test_a_mark_may_get_better_or_stay_but_not_worse():
    bar = {"accepted": {"a": [2, 100], "b": [0, 10], "gone": [0, 5]}, "never_above": {"b": 0.1, "new": 0.0}}
    against = quality_gate.judge({"a": Mark(3, 200), "b": Mark(1, 10), "new": Mark(0, 4)}, bar)
    assert against == {"b": "worse than accepted", "gone": "not measured any more"}
    against = quality_gate.judge({"a": Mark(3, 100), "b": Mark(2, 10), "new": Mark(1, 4), "gone": Mark(0, 5)}, bar)
    assert against == {"a": "worse than accepted", "b": "above the limit", "new": "above the limit"}
    by_chance = {"accepted": {"a": [2, 100]}, "never_above": {}, "by_chance": {"a": 2}}
    assert quality_gate.judge({"a": Mark(4, 100)}, by_chance) == {"a": "worse than accepted, by no more than chance"}
    assert quality_gate.judge({"a": Mark(5, 100)}, by_chance) == {"a": "worse than accepted"}


def test_a_question_nobody_asked_is_not_a_model_that_does_not_answer(tmp_path):
    """The product goes on without a model that is down. An exam must not."""
    with RecordedModel(tmp_path / "none.jsonl"), pytest.raises(NotRecorded):
        explain.explain_oa(NOTICE)


def test_the_answers_of_one_computer_count_on_another(asked, monkeypatch, tmp_path):
    """The marker in the instructions is keyed with the installation's secret."""
    path = tmp_path / "answers.jsonl"
    monkeypatch.setattr(settings, "JWT_SECRET", "here-0123456789abcdef-0123456789abcdef")
    with RecordedModel(path, ask=True):
        here, _ = explain.explain_oa(NOTICE)
    monkeypatch.setattr(settings, "JWT_SECRET", "there-0123456789abcdef-0123456789abcdef")
    asked.clear()
    with RecordedModel(path):
        there, _ = explain.explain_oa(NOTICE)
    assert here == there and here.issues and not asked


def test_an_interrupted_exam_goes_on_and_drops_what_nobody_asks_any_more(asked, tmp_path):
    path = tmp_path / "answers.jsonl"
    with RecordedModel(path, ask=True):
        explain.explain_oa(NOTICE)
    before = len(asked)
    with RecordedModel(path, ask=True) as model:
        explain.explain_oa(NOTICE.replace("夾具", "卡榫"))
    assert len(asked) == 2 * before
    assert model.forget_the_unused() == before
    assert len(RecordedModel(path).kept) == before


def test_a_computer_that_goes_off_costs_one_answer_at_most(asked, monkeypatch, tmp_path):
    path, real = tmp_path / "answers.jsonl", llm_client._real_ollama
    on_disk = []

    def _looks_at_the_file(*question):
        on_disk.append(len(path.read_text(encoding="utf-8").splitlines()))
        return real(*question)

    monkeypatch.setattr(llm_client, "_real_ollama", _looks_at_the_file)
    with RecordedModel(path, ask=True):
        explain.explain_oa(NOTICE)
    assert on_disk == list(range(1, len(asked) + 1))  # the first line says what they were made with

    whole = path.read_text(encoding="utf-8")
    path.write_text(whole[:-9], encoding="utf-8", newline="\n")
    assert len(RecordedModel(path).kept) == len(asked) - 1
    with RecordedModel(path, ask=True):
        explain.explain_oa(NOTICE)
    again = RecordedModel(path).kept
    assert [a["question"] for a in again.values()] == sorted(again) and len(again) == len(on_disk) - 1


def test_an_answer_without_an_end_is_a_mistake_and_not_a_model_that_is_down(asked, monkeypatch, tmp_path):
    """It is kept like any other, so the exam shows it on every computer."""
    path, answer = tmp_path / "answers.jsonl", llm_client._real_ollama

    def _on_and_on(system, user, model, intent):
        if intent == "explain_oa":
            raise llm_client.LocalContextExceeded("the answer broke off after 4096 tokens")
        return answer(system, user, model, intent)

    monkeypatch.setattr(llm_client, "_real_ollama", _on_and_on)
    notice = {"group": "cases", "text": NOTICE, "claims": [1]}
    with RecordedModel(path, ask=True) as model:
        row = eval_plain_explanations.read(model, "made-up", notice)
        assert (row["shown"], row["uncovered"], model.broke_off) == (0, 1, 1)
    monkeypatch.setattr(llm_client, "_real_ollama", None)
    with RecordedModel(path) as model:
        assert eval_plain_explanations.read(model, "made-up", notice) == row
        assert model.broke_off == 1


def test_answers_of_two_models_are_never_mixed(asked, monkeypatch, tmp_path):
    path = tmp_path / "answers.jsonl"
    with RecordedModel(path, ask=True):
        explain.explain_oa(NOTICE)
    monkeypatch.setattr(settings, "LLM_MODEL_LOCAL", "another:7b")
    with pytest.raises(SystemExit, match="another file"), RecordedModel(path, ask=True):
        pass


def test_the_settings_are_back_after_an_exam(asked, tmp_path):
    before = (settings.LLM_MODE, settings.JWT_SECRET, llm_client._real_ollama)
    with RecordedModel(tmp_path / "a.jsonl", ask=True):
        assert settings.LLM_MODE == "local" and recorded_model.made_with()["model"] == settings.LLM_MODEL_LOCAL
    assert (settings.LLM_MODE, settings.JWT_SECRET, llm_client._real_ollama) == before


def test_this_version_has_passed_the_exam(capsys):
    assert quality_gate.main([]) == 0, capsys.readouterr().out
