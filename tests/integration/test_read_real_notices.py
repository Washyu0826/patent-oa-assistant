"""The command that reads a folder of real notices: what a person is asked to judge, and
that nothing of a notice goes anywhere but into that folder."""

from __future__ import annotations

from pathlib import Path

import pytest

from backend.shared.config import settings
from scripts import make_reading_sheet, read_real_notices

ROOT = Path(__file__).resolve().parents[2]
NOTICE = (ROOT / "data/cases/CASE-DEMO-006/oa.txt").read_text(encoding="utf-8")


def _as_pdf(text: str) -> bytes:
    """Drawn here: the PDFs in data/oa_samples/ are not in git."""
    import fitz

    doc = fitz.open()
    page = doc.new_page(height=3000)
    assert page.insert_textbox(fitz.Rect(40, 40, 560, 2960), text, fontname="china-t", fontsize=10) > 0
    return doc.tobytes()


def test_a_folder_of_notices_becomes_one_page_to_judge(gateway_client, patched_ai_engine, monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "GUEST_ACCESS_ENABLED", True)
    (tmp_path / "一.txt").write_text(NOTICE, encoding="utf-8")
    other = (ROOT / "data/cases/CASE-DEMO-001/oa.txt").read_text(encoding="utf-8")
    (tmp_path / "二.pdf").write_bytes(_as_pdf(other))
    (tmp_path / "三.pdf").write_bytes(b"this is no PDF")
    (tmp_path / "readme.md").write_text("not a notice", encoding="utf-8")

    rows, cards = read_real_notices.read_folder(gateway_client, tmp_path)

    by_name = {r["file"]: r for r in rows}
    assert set(by_name) == {"一.txt", "二.pdf", "三.pdf"}
    assert "failed" in by_name["三.pdf"] and "answer" in by_name["二.pdf"]
    first = [c for c in cards if c.notice == "一"]
    said = by_name["一.txt"]["answer"]["plain_explanation"]
    assert [c.kind for c in first[:2]] == ["期限", "請求項"]
    assert "審查意見通知函" in first[0].said and "沒有讀到" not in first[0].said
    assert sum(c.kind == "理由" for c in first) == len(said["objections"]) > 0
    assert sum(c.kind == "句子" for c in first) == len(said["issues"]) > 0
    assert all("<mark>" in c.original for c in first if c.kind == "句子")


def test_what_a_notice_says_cannot_become_part_of_the_page():
    card = make_reading_sheet.Card("句子", "<b>x</b>", "a", "<script>1</script>", make_reading_sheet.tidy("<img src=x>"))
    page = make_reading_sheet.page([card], "\"><script>2</script>")
    assert page.count("<script>") == 1 and "<img" not in page and "<b>x" not in page


@pytest.mark.parametrize(
    "folder, gateway",
    [(ROOT / "data" / "real", "http://127.0.0.1:8010"), (Path("/somewhere/else"), "https://patentmind.example.com")],
)
def test_real_notices_stay_out_of_the_repository_and_on_this_computer(folder, gateway):
    with pytest.raises(SystemExit):
        read_real_notices.main([str(folder), "--gateway", gateway])
