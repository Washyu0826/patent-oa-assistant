"""The documents a visitor reads: every link in them leads somewhere."""

import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
READ_BY_VISITORS = [
    "README.md",
    "README.en.md",
    "CONTRIBUTING.md",
    "SECURITY.md",
    "ops/README.md",
    "ops/DR_RUNBOOK.md",
    "docs/README.md",
    "docs/PRODUCTION_PLAN.md",
    "docs/THREAT_MODEL.md",
    "docs/ATTORNEY_VERSION.md",
    "docs/ATTORNEY_VERSION.en.md",
    "docs/evaluation/README.md",
    "docs/reports/CASE_STUDY_comparison_check_2027-01.md",
]


def _anchors(text: str) -> set[str]:
    """As GitHub makes them from the headings."""
    headings = re.findall(r"^#+ (.+)$", text, re.M)
    return {re.sub(r"[^\w\- ]", "", re.sub(r"[`*]", "", h)).strip().lower().replace(" ", "-") for h in headings}


@pytest.mark.parametrize("name", READ_BY_VISITORS)
def test_every_link_leads_somewhere(name):
    page = ROOT / name
    text = re.sub(r"```.*?```", "", page.read_text(encoding="utf-8"), flags=re.S)
    dead = []
    for link in re.findall(r"\]\(([^)\s]+)\)", text):
        if re.match(r"[a-z]+:", link):
            continue
        path, _, anchor = link.partition("#")
        target = page.parent / path if path else page
        if not target.exists() or (anchor and anchor not in _anchors(target.read_text(encoding="utf-8"))):
            dead.append(link)
    assert not dead


def test_the_marks_written_down_are_the_accepted_ones():
    """A new bar (``quality_gate.py --accept``) that nobody tells the reader about is an old number on the first page."""
    accepted = json.loads((ROOT / "docs/evaluation/marks.json").read_text(encoding="utf-8"))["accepted"]
    page = (ROOT / "docs/evaluation/README.md").read_text(encoding="utf-8")
    assert {name: mark for name, mark in accepted.items() if "| {}／{:,} |".format(*mark) not in page} == {}
    stopped, kept = (f"{accepted[name][1]:,}" for name in ("wrong_facts_shown", "right_facts_refused"))
    zh, en = ((ROOT / name).read_text(encoding="utf-8") for name in ("README.md", "README.en.md"))
    assert f"{stopped} 句全部擋下，沒改過的 {kept} 句全部留下" in zh and f"{len(accepted)} 項錯誤率" in zh
    assert f"All {stopped} sentences" in en and f"all {kept} unchanged ones" in en and f"{len(accepted)} error rates" in en
