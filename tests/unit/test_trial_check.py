"""The web trial runs the check of a sentence in the visitor's browser (frontend/src/trial).

There it has nothing but the five files the page carries and Python's standard library.
Here the same program runs the same way: those files alone, in an empty folder.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
TRIAL = ROOT / "frontend/src/trial"
PAGE = (TRIAL / "check.js").read_text(encoding="utf-8")
SAMPLES = (ROOT / "frontend/src/lib/letterSample.js").read_text(encoding="utf-8")
TRICKS = json.loads((TRIAL / "tricks.json").read_text(encoding="utf-8"))
STOPPED_FOR = {
    "claim": "claim_not_found",
    "reason": "wrong_reason",
    "number": "unsourced_number",
    "all_clear": "contradicts_notice",
    "document": "unsourced_reference",
    "meaning": None,  # gets no fact wrong: the second reading has to find it
}


@pytest.fixture(scope="module")
def verdicts(tmp_path_factory) -> dict[str, dict]:
    """What the check says to every trick, on both samples, with the sentence each trick
    takes the place of."""
    folder = tmp_path_factory.mktemp("browser")
    carried = re.findall(r"from '\.\./\.\./\.\./(backend/ai_engine/\w+\.py)\?raw'", PAGE)
    assert len(carried) == 5
    for path in carried:
        (folder / path).parent.mkdir(parents=True, exist_ok=True)
        (folder / path).write_bytes((ROOT / path).read_bytes())
    asked = {}
    for sample, name in (("short", "SAMPLE_NOTICE"), ("long", "LONG_SAMPLE_NOTICE")):
        lines = json.loads((TRIAL / f"recordings/{sample}.json").read_text(encoding="utf-8"))["lines"]
        facts, said = lines[0][1]["plain_explanation"], lines[-2][1]["plain_explanation"]
        issue = {k: said["issues"][0][k] for k in ("claims", "plain", "quote")}
        cleared = str(facts["unchallenged_claims"][0])
        tricks = {k: {**issue, "plain": s.replace("{cleared}", cleared)} for k, s in TRICKS.items()}
        notice = re.search(rf"\b{name} = `(.*?)`", SAMPLES, re.S)[1]
        asked[sample] = {"notice": notice, "sentences": {"untouched": issue, **tricks}}
    program = re.search(r"const PROGRAM = `(.*?)`;", PAGE, re.S)[1]
    code = f"import sys; sys.path.insert(0, {str(folder)!r})\n{program}\n" + (
        "asked = json.loads(sys.stdin.buffer.read())\n"
        "print(json.dumps({s: {k: json.loads(check(a['notice'], json.dumps(x))) "
        "for k, x in a['sentences'].items()} for s, a in asked.items()}))"
    )
    ran = subprocess.run(
        [sys.executable, "-I", "-c", code], input=json.dumps(asked).encode(), capture_output=True, timeout=60
    )
    assert ran.returncode == 0, ran.stderr.decode(errors="replace")
    return json.loads(ran.stdout)


@pytest.mark.parametrize("sample", ["short", "long"])
def test_the_tricks_do_what_the_page_says(verdicts, sample):
    assert {k: v["reason"] for k, v in verdicts[sample].items() if k != "untouched"} == STOPPED_FOR


@pytest.mark.parametrize("sample", ["short", "long"])
def test_the_sentence_the_model_wrote_passes(verdicts, sample):
    assert verdicts[sample]["untouched"]["reason"] is None


def test_the_page_states_the_measured_figures():
    summary = json.loads(
        (ROOT / "docs/evaluation/source_check_attacks_2027-01-01.json").read_text(encoding="utf-8")
    )["summary"]
    figures, meaning = json.loads((TRIAL / "measured.json").read_text(encoding="utf-8")), summary["meaning_only"][0]
    assert figures == {
        "notices": summary["notices"] - 75,
        "passages": 75,
        "wrong": summary["attacks_sent"],
        "right": summary["genuine_statements"],
        "meaning": meaning["sent"],
        "missed": meaning["sent"] - meaning["caught"],
    }
    # All stopped, all kept, none stopped: as the page says.
    assert summary["attacks_caught"] == summary["attacks_sent"]
    assert summary["genuine_kept"] == summary["genuine_statements"]
