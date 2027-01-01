"""The count of sentences read the wrong way round (scripts/eval_statements.py)."""

from __future__ import annotations

import json

from backend.ai_engine import notice_text
from scripts import eval_statements


def _sentences() -> list[dict]:
    files = (eval_statements.SENTENCES, eval_statements.UNSEEN)
    return [e for f in files for e in json.loads(f.read_text(encoding="utf-8"))["sentences"]]


def test_each_way_of_being_wrong_is_counted():
    text = "引證1設有卡榫，惟未揭示磁鐵。請求項2限定夾角為30度。"
    cells = [
        ("卡榫", "has"),
        ("卡榫", "lacks"),  # the key says it lacks one: read the wrong way round
        ("磁鐵", "lacks"),
        ("磁鐵", "neither"),  # … and a verdict where the key has none
        ("夾角為30度", "neither"),
        ("夾角為30度", "has"),  # left to the reader
    ]
    entry = {"id": "x", "text": text, "cells": [{"feature": f, "document": 1, "says": s} for f, s in cells]}
    result = eval_statements.examine([entry])
    assert result["summary"]["read_the_wrong_way_round"] == {"n": 2, "of": 6}
    assert result["summary"]["left_to_the_reader"] == {"n": 1, "of": 4}
    assert [(e["feature"], e["says"], e["read"]) for e in result["errors"]] == [
        ("卡榫", "lacks", "has"),
        ("磁鐵", "neither", "lacks"),
        ("夾角為30度", "has", "silent"),
    ]


def test_read_both_ways_is_not_read():
    text = "引證1第3圖顯示之握把設有卡榫。引證1並未揭示卡榫。"
    assert eval_statements.read(text, "卡榫", 1) is None


def test_every_label_can_be_checked():
    """The feature stands in the passage word for word, and the document is named there."""
    entries = _sentences()
    assert len({e["id"] for e in entries}) == len(entries)
    for e in entries:
        named = notice_text.documents_in(e["text"])
        for c in e["cells"]:
            assert c["feature"] in e["text"] and c["document"] in named, e["id"]
            assert c["says"] in ("has", "lacks", "neither")
