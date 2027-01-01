"""Reading a letter from paper: the words → text step, the picture step, and (on
Windows) the whole way through the recogniser built into the system.

What matters is not that every character is right but that the rules read the
same facts from the photo as from the letter: the issue date, the period, which
claims are objected to and which are not.
"""

from __future__ import annotations

import io
import json
import re
import struct
import subprocess
import time
import unicodedata
import zlib
from difflib import SequenceMatcher
from pathlib import Path, PureWindowsPath

import numpy as np
import pytest

from backend import reader
from backend.ai_engine import explain, ocr_letter, ocr_text, ocr_windows, pdf_parser
from backend.ai_engine.oa_analyzer import extract_received_date
from backend.ai_engine.ocr_text import OcrPage, OcrWord, letter_text
from backend.reader import opener
from backend.shared.config import settings

SIZE = 30  # character height of the laid-out test pages
COLUMNS = 20  # characters per full line


def _bare(text: str) -> str:
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", text))


def _invented_stops(printed: str, read: str) -> list[str]:
    """Full stops in ``read`` that the paper does not have, with what is before them."""
    want, got = _bare(printed), _bare(read)
    ops = SequenceMatcher(None, want, got, autojunk=False).get_opcodes()
    return [got[max(0, c - 8) : d] for op, a, b, c, d in ops if got[c:d].count("。") > want[a:b].count("。")]


def _lay_out(*lines: str, gap: int = 4, first: int = 0) -> OcrPage:
    """Lines as a recogniser reports them: one word per Chinese character, one per
    Latin run, each with its box. A space in ``lines`` leaves a small gap; 「~」
    leaves a wide one."""
    page = OcrPage(width=COLUMNS * SIZE + 200, height=2000)
    for n, line in enumerate(lines, first):
        x = 100
        for token in re.findall(r"[!-}]+|~|\s|[^\s!-~]", line):
            if token == "~":
                x += 2 * SIZE
            elif token.isspace():
                x += SIZE // 3
            else:
                width = sum(SIZE if ord(c) > 0x2E7F or c in "「」『』…" else SIZE // 2 for c in token)
                page.words.append(OcrWord(n, x, 100 + n * 50, width - gap, SIZE, token))
                x += width
    return page


def _text(*lines: str) -> str:
    return letter_text([_lay_out(*lines)])[0]


def _wrapped(*paragraphs: str) -> list[str]:
    """Break paragraphs where the paper ends, as a printer does."""
    lines = []
    for paragraph in paragraphs:
        line, used = "", 0
        for token in re.findall(r"[!-~]+|[^!-~]", paragraph):
            width = sum(2 if ord(c) > 0x2E7F or c in "「」『』…" else 1 for c in token)
            if line and used + width > 2 * COLUMNS and token not in "，。、；：」）":
                lines.append(line)
                line, used = "", 0
            line += token
            used += width
        lines.append(line)
    return lines


# --------------------------------------------------------------------------- #
# Words → text
# --------------------------------------------------------------------------- #


def test_chinese_characters_are_not_spaced_and_numbers_are_whole():
    assert _text("中華民國 1 14 年 5 月 29 日") == "中華民國114年5月29日"


def test_a_wide_gap_is_a_space():
    assert _text("受文者：林大川~君") == "受文者：林大川 君"


def test_latin_words_keep_their_space():
    page = OcrPage(words=[OcrWord(0, 0, 0, 60, SIZE, "35"), OcrWord(0, 80, 0, 80, SIZE, "U.S.C.")])
    assert letter_text([page]) == ["35 U.S.C."]


def test_wrapped_lines_become_paragraphs_and_heads_keep_their_line():
    letter = [
        "(一)本案依申請人申請時所送內容審查，其請求項共計5項，合先敘明。",
        "(二)本案請求項1有不符專利法第22條第2項之情形，依引證一即可輕易完成，不具進步性。",
        "二、本案如有修正，應依專利法第43條之規定辦理，並請依規定撰寫。",
    ]
    lines = _wrapped(*letter)
    assert len(lines) > 5  # it really was broken up
    assert _text(*lines).splitlines() == letter


def test_a_head_is_found_where_the_full_stop_before_it_was_lost():
    """In a dim photo the last 「。」 went missing at the very edge of a full line,
    and the objection merged with the paragraph that clears the other claims."""
    lines = _wrapped("(一)本案請求項4記載該定位銷，並未見有定位銷之先行詞不明確")
    assert len(lines[-2]) > 15
    text = _text(*lines[:-1], "(二)本案請求項3，並未發現不予專利理由。")
    assert [p[:3] for p in text.splitlines()] == ["(一)", "(二)"]


def test_a_slanted_photo_keeps_its_sentences_whole():
    """The word boxes of the photo the installation package comes with. It is taken
    at a slant, so the paper is wider at the bottom: measured against the longest
    line, 「…請於文到次日起2個月內」 looked like the end of a paragraph, got a full
    stop, and that broken sentence was quoted as the source of the deadline."""
    seen = json.loads((Path(__file__).parents[1] / "data/letter_photo_words.json").read_text(encoding="utf-8"))
    page = OcrPage(seen["width"], seen["height"], seen["angle"], [OcrWord(*w) for w in seen["words"]])
    text = letter_text([page])[0]
    assert "請於文到次日起2個月內提出申復說明或修正。屆期未申復說明或修正者" in text
    assert _invented_stops("\n".join(seen["printed"]), text) == []
    # Paragraph by paragraph the letter that was printed.
    assert [_bare(p)[:4] for p in text.splitlines()] == [_bare(p)[:4] for p in seen["printed"]]
    explained, _meta = explain.explain_oa(text)
    assert explained.period_quote.startswith("主旨") and explained.period_quote.endswith("申復說明或修正。")


@pytest.mark.parametrize("widening", [-0.18, 0.0, 0.18])
def test_the_edge_of_the_paper_may_slant(widening):
    """A full line with its full stop at the very edge, in the middle of a paragraph.
    At a slant such a line is up to six characters shorter than the longest one."""
    letter = [
        f"({n})本案請求項所載之發明顯然不具進步性。依引證一之內容，任何人都可以輕易完成，理由詳見檢索報告所載。"
        for n in "一二三四五六"
    ]
    lines = _wrapped(*letter)
    assert [line[-1] for line in lines[::3]] == ["。"] * 6
    page = _lay_out(*lines)
    for w in page.words:  # the further down, the wider (or narrower) the lines
        w.x = round(w.x * (1 + widening * w.y / 1000))
    assert letter_text([page])[0].splitlines() == letter


@pytest.mark.parametrize("pieces", [1, 2])
@pytest.mark.parametrize("rise", [-0.08, -0.04, 0.0, 0.04, 0.08])
def test_lines_that_rise_or_fall_stay_whole_and_in_order(rise, pieces):
    """A recogniser may return a wide line in two pieces. Where the line rises to
    the right, the right piece came out in front of the left one, and what the
    second reference discloses was read as disclosed by the first. Nor is there a
    blank line between a full line and a short one that hangs lower."""
    letter = [
        "(一)本案請求項1有不符專利法第22條第2項之情形。引證一已揭露以偏心凸輪帶動夾臂；引證二已揭露扭力彈簧。"
        "所屬技術領域中具有通常知識者，依引證一及引證二之組合即可輕易完成請求項1之發明，不具進步性。",
        "(二)本案請求項2，現今並未發現不予專利理由。",
        "二、本案如有修正，應依規定辦理，並請依專利修正申請書之規定撰寫。",
    ]
    lines = _wrapped(*letter)
    assert "由。" in lines  # two characters below a full line
    page = _lay_out(*lines)
    for w in page.words:
        w.y = round(w.y - rise * w.x)
        w.line = 2 * w.line + (pieces == 2 and w.x > 100 + COLUMNS * SIZE / 2)
    assert letter_text([page])[0].splitlines() == letter


@pytest.mark.parametrize("read", ["中民國115年12月7日", "中民國115年12月7", "中華民國115年12月7"])
def test_the_issue_date_line_gets_its_lost_character_back(read):
    assert _text(f"發文日期：{read}") == "發文日期：中華民國115年12月7日"


def test_a_long_number_that_moves_to_the_next_line_ends_nothing():
    """The line before it stays six characters short, in the middle of a sentence."""
    text = _text(
        "(一)本案依申請人申請時所送內容審查，其",
        "請求項1之技術特徵已見於引證",
        "TW209960021123，且所屬技術領域中之人",
        "即可輕易完成，不具進步性。",
        "(二)其餘請求項未發現不予專利理由。",
    )
    assert "已見於引證TW209960021123，且所屬" in text and text.count("\n") == 1


def test_a_reference_broken_over_the_line_is_not_a_head():
    text = _text("(一)本案請求項1所載之發明其理由如說明一", "(二)所述，不具進步性。")
    assert text == "(一)本案請求項1所載之發明其理由如說明一(二)所述，不具進步性。"


def test_a_paragraph_may_end_without_the_full_stop_but_none_is_guessed():
    """Clearly half a line: the paragraph is over. What follows has no head, so
    whether a full stop belonged there is not known, and none is added."""
    text = _text("(一)本案依申請人申請時所送內容審查，其", "請求項共計5項", "請求項5內容如下")
    assert text.splitlines()[0].endswith("請求項共計5項")


FULL_ROW = "本案請求項所載之發明依引證一即可輕易完成"


@pytest.mark.parametrize("next_line", ["二、本案如有修正，應依規定辦理。", "正本：林大川君"])
def test_a_full_stop_lost_near_the_edge_still_ends_the_paragraph(next_line):
    """Five characters short is too little to end a sentence by itself. With a head
    or a header line below, it is enough, and the full stop is put back."""
    assert len(FULL_ROW) == COLUMNS
    text = _text("(一)" + FULL_ROW[:18], FULL_ROW, FULL_ROW[:15], next_line)
    assert text.splitlines() == ["(一)" + FULL_ROW[:18] + FULL_ROW + FULL_ROW[:15] + "。", next_line]


@pytest.mark.parametrize("read", ["(、)", "(·)", "(口)", "( 、 )"])
@pytest.mark.parametrize("stop", ["。", ""])
def test_a_bracketed_head_that_lost_its_numeral_is_numbered_on(read, stop):
    """In two photos taken at a steep angle 「(四)」 came out as 「(、)」. The paragraph
    that clears claims 3 and 5 ran on from the objection to claim 4, and claim 4
    was reported as not objected to."""
    objection = "(三)本案請求項4有不符專利法第26條第2項之情形，請求項4所載定位銷並未見有其先行詞"
    lines = _wrapped(objection)
    # The last line is full, so its length does not tell that the paragraph is over.
    assert len(lines) == 2 and _lay_out(lines[-1]).words[-1].x > _lay_out(lines[0]).words[-1].x - SIZE
    text = _text(
        "主旨：請於文到次日起2個月內申復。",
        "(一)本案請求項共計5項。",
        "(二)本案請求項1、2有不符專利法第22條",
        "第2項之情形，不具進步性。",
        *lines[:-1],
        lines[-1] + stop,
        read + "本案請求項3、5，並未發現不予專利理",
        "由。",
    )
    assert text.splitlines()[-2:] == [objection + "。", "(四)本案請求項3、5，並未發現不予專利理由。"]
    explained, _meta = explain.explain_oa(text)
    assert (explained.challenged_claims, explained.unchallenged_claims) == ([1, 2, 4], [3, 5])


@pytest.mark.parametrize("subject", ["、旨：", "旨：", "· 旨："])
def test_a_label_without_its_first_character_is_not_numbered(subject):
    """「主旨」 came out as 「、旨」 and was made paragraph 一; every number after it was
    one too high, and the quote for the deadline began in the letterhead."""
    text = _text(
        "速別：普通件",
        subject + "本案經審查有說明一所述情事，請於文",
        "到次日起2個月內提出申復。",
        "、明：",
        "、本案經審查認為：",
        "(一)本案請求項1不具進步性。",
        "、本案如有修正，應依規定辦理。",
    )
    assert [p[:3] for p in text.splitlines()] == ["速別：", "主旨：", "說明：", "一、本", "(一)", "二、本"]
    explained, _meta = explain.explain_oa(text)
    assert explained.period_quote.startswith("主旨：")


def test_the_words_that_start_the_period_are_read_as_what_they_are():
    assert "文到次日起2個月" in _text("主旨：請於文到次0起2個月內申復。")


@pytest.mark.parametrize("start", ["(註)", "(1)", "(A)", "(人)"])
def test_other_things_in_brackets_are_not_made_heads(start):
    text = _text("(一)本案請求項共計5項。", start + "以下省略。")
    assert text.splitlines()[-1].endswith(start + "以下省略。")


def test_a_full_stop_read_as_a_comma_does_not_swallow_the_next_head():
    """From a low-resolution photo: the comma stays as it was read, but half a line
    is empty after it and the next line opens with a head that lost its numeral."""
    text = _text("二、" + FULL_ROW[:18], FULL_ROW, "之規定撰寫，", "、若需當面示範或說明者，請敘明。")
    assert [p[:4] for p in text.splitlines()] == ["二、本案", "三、若需"]
    assert text.splitlines()[0].endswith("之規定撰寫，")


def test_a_page_crammed_with_rows_does_not_keep_the_server_busy():
    """Anyone may send a photo without an account. Trying every pair of rows as the
    edge of the paper took 13 seconds for 400 rows, and eight times that for 800."""
    page = _lay_out(*[FULL_ROW] * 800)
    started = time.perf_counter()
    letter_text([page])
    assert time.perf_counter() - started < 15


def test_boxes_without_a_height_do_not_fail():
    page = OcrPage(10, 10, 0, [OcrWord(0, 0, 0, 5, 0, "申"), OcrWord(1, 0, 9, 5, 0, "請")])
    assert _bare(letter_text([page])[0]) == "申請"


def test_a_wrapped_line_that_starts_like_a_head_is_not_one():
    """「引證一、二、三之組合」 broken after 一、: 「二、三」 begins the next line."""
    lines = _wrapped("一、本案請求項1、2所載之發明，依引證一、二、三之組合即可輕易完成，不具進步性。")
    assert any(line.startswith("二、三") for line in lines)
    assert _text(*lines).count("\n") == 0


def test_header_lines_keep_their_own_line():
    text = _text("聯絡人：許文彥", "發文日期：中華民國115年12月7日", "速別：普通件")
    assert text.splitlines()[1] == "發文日期：中華民國115年12月7日"


def test_lost_strokes_are_numbered_on_across_pages():
    first = _lay_out("、本案經審查認為：", "(-)本案請求項共計5項。", "(=)本案請求項1不具進步性。")
    second = _lay_out("、本案如有修正，應依規定辦理。", "、檢送檢索報告1份。")
    a, b = letter_text([first, second])
    assert [p[:3] for p in a.splitlines()] == ["一、本", "(一)", "(二)"]
    assert [p[:2] for p in b.splitlines()] == ["二、", "三、"]


@pytest.mark.parametrize(
    ("seen", "meant"),
    [
        ("中華民國II5年II月7日", "中華民國115年11月7日"),
        ("中華民國Ⅱ5年12月7日", "中華民國115年12月7日"),
        ("其中第|項為獨立項", "其中第1項為獨立項"),
        ("其中第|", "其中第1"),
        ("請求項II、3不符規定", "請求項II、3不符規定"),  # could be a formula: left alone
        ("如式(II)所示之化合物II", "如式(II)所示之化合物II"),
        ("發文字豌：(115)智專二字第11599000420豌", "發文字號：(115)智專二字第11599000420號"),
        ("聯絡人·許文彥", "聯絡人：許文彥"),
        ("不具進步性·屆期未申復", "不具進步性。屆期未申復"),
        ("先行词,致使", "先行詞，致使"),
        ("電話:(02)27000001", "電話：(02)27000001"),
        ("時間10:30", "時間10:30"),
        ("發文日期：中民國115年12月7", "發文日期：中華民國115年12月7日"),
    ],
)
def test_misreadings_with_one_possible_meaning(seen, meant):
    assert ocr_text._tidy(seen) == meant


def test_the_lost_full_stop_comes_back_only_where_a_sentence_ends():
    body = "(二)本案請求項1有不符專利法第22條第2項之情形，不具進步性"
    assert _text(*_wrapped(body), "正本：林大川君").splitlines() == [body + "。", "正本：林大川君"]
    # At the foot of a page the sentence may run on.
    first, _second = letter_text([_lay_out(*_wrapped(body)), _lay_out("三、檢送檢索報告1份。")])
    assert not first.endswith("。")


def test_a_speck_beside_the_paper_changes_nothing():
    """It used to make every line look short, and cut every paragraph in pieces."""
    lines = _wrapped("(一)本案依申請人申請時所送內容審查，就其申請專利範圍所載，其請求項共計5項，其中第1項為獨立項，合先敘明。")
    clean = _lay_out(*lines)
    dirty = _lay_out(*lines)
    dirty.words.append(OcrWord(9, 1500, 120, 20, 25, "i."))
    assert letter_text([dirty]) == letter_text([clean])


def test_an_empty_page_is_empty():
    assert letter_text([OcrPage(), _lay_out("副本：")]) == ["", "副本："]


def test_plain_lines_without_boxes_follow_the_same_rules():
    page = ocr_text.plain_to_page("(一) 本 案 依 申 請 人 申 請 時 所 送 內 容 審\n查 其 請 求 項 共 計 5 項 。\n(二) 本 案 請 求 項 1")
    assert [p[:3] for p in letter_text([page])[0].splitlines()] == ["(一)", "(二)"]


# --------------------------------------------------------------------------- #
# The picture
# --------------------------------------------------------------------------- #


PAPER = np.full((40, 60), 230, dtype=np.uint8)


def _jpeg(width: int, height: int, orientation: int | None = None) -> bytes:
    import fitz

    pix = fitz.Pixmap(fitz.csGRAY, fitz.IRect(0, 0, width, height))
    pix.clear_with(230)
    data = pix.tobytes("jpeg")
    if orientation is None:
        return data
    tiff = b"II*\x00" + struct.pack("<IHHHIHHI", 8, 1, 0x0112, 3, 1, orientation, 0, 0)
    app1 = b"Exif\x00\x00" + tiff
    return data[:2] + b"\xff\xe1" + struct.pack(">H", len(app1) + 2) + app1 + data[2:]


@pytest.mark.parametrize(
    ("orientation", "shape"), [(None, (40, 60)), (1, (40, 60)), (3, (40, 60)), (6, (60, 40)), (8, (60, 40))]
)
def test_a_photo_is_turned_the_way_the_phone_says(orientation, shape):
    [(said, pixels)] = opener.photo(_jpeg(60, 40, orientation), {"kind": "jpeg"})
    assert (said["height"], said["width"]) == shape and len(zlib.decompress(pixels)) == 2400


@pytest.mark.parametrize(
    ("orientation", "corner"),  # where the stored top-left pixel ends up
    [(1, (0, 0)), (2, (0, -1)), (3, (-1, -1)), (4, (-1, 0)), (5, (0, 0)), (6, (0, -1)), (7, (-1, -1)), (8, (-1, 0))],
)
def test_every_exif_orientation(orientation, corner):
    a = np.zeros((2, 3), dtype=np.uint8)
    a[0, 0] = 9
    assert opener.upright(a, orientation)[corner] == 9


@pytest.mark.parametrize(
    ("data", "kind"),
    [
        (b"", "jpeg"),
        (b"GIF89a", "png"),
        (_jpeg(60, 40), "png"),
        (_jpeg(60, 40)[:30], "jpeg"),
        (b"\x89PNG\r\n\x1a\n" + b"\x00\x00\x00\rIHDR" + struct.pack(">II", 60, 40), "png"),
    ],
    ids=["empty", "gif", "jpeg-called-png", "cut-in-its-header", "header-only"],
)
def test_a_broken_file_is_refused(data, kind):
    with pytest.raises(opener.Refused):
        list(opener.photo(data, {"kind": kind}))


def test_a_picture_too_large_is_refused_from_its_header(monkeypatch):
    monkeypatch.setattr("PIL.Image.open", lambda *_a, **_k: pytest.fail("the pixels were unpacked"))
    bomb = b"\x89PNG\r\n\x1a\n" + b"\x00\x00\x00\rIHDR" + struct.pack(">II", 60_000, 60_000) + bytes(40)
    with pytest.raises(opener.Refused, match="too large"):
        list(opener.photo(bomb, {"kind": "png"}))


def test_the_bitmap_handed_over_is_the_picture():
    import fitz

    a = (np.arange(7 * 5) * 7 % 256).astype(np.uint8).reshape(7, 5)
    pix = fitz.Pixmap(ocr_letter._bmp(a))
    got = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.stride)[:, :: pix.n]
    assert (got[:, :5] == a).all()


def test_a_dark_photo_becomes_dark_letters_on_white():
    a = np.full((400, 400), 70, dtype=np.uint8)
    a[:, 200:] = 45  # the hand's shadow
    a[100:104, 50:350] = 12  # ink
    out = ocr_letter._prepared(a)
    paper = [out[300, 50], out[300, 350]]
    assert min(paper) > 200 and out[102, 60] < 60 and out[102, 340] < 60


# --------------------------------------------------------------------------- #
# Which recogniser, and what is said when there is none
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    ("wanted", "windows", "tesseract", "chosen"),
    [
        ("auto", True, True, "windows-ocr"),
        ("auto", False, True, "tesseract"),
        ("auto", False, False, None),
        ("tesseract", True, True, "tesseract"),
        ("windows", False, True, None),
        ("off", True, True, None),
        ("vision", True, True, None),  # no such thing here: nothing leaves the machine
    ],
)
def test_engine_choice(monkeypatch, wanted, windows, tesseract, chosen):
    monkeypatch.setattr(settings, "APPLICANT_OCR", wanted)
    monkeypatch.setattr(ocr_windows, "is_available", lambda: windows)
    monkeypatch.setattr(ocr_letter.shutil, "which", lambda _name: "/usr/bin/tesseract" if tesseract else None)
    assert ocr_letter.engine() == chosen


def test_tesseract_is_piped_not_filed(monkeypatch):
    """pytesseract would write the letter to a temporary file and read it back."""
    seen = {}

    def _run(args, **kw):
        seen.update(args=args, **kw)
        return subprocess.CompletedProcess(args, 0, "主 旨 : 第 115999042 號\n".encode(), b"")

    monkeypatch.setattr(ocr_letter, "engine", lambda: "tesseract")
    monkeypatch.setattr(ocr_letter.shutil, "which", lambda _name: "/usr/bin/tesseract")
    monkeypatch.setattr(subprocess, "run", _run)
    assert ocr_letter.read_pages([PAPER]) == (["主旨：第115999042號"], "tesseract")
    assert seen["args"][1:3] == ["stdin", "stdout"] and seen["input"].startswith(b"\x89PNG")


def test_no_engine_is_an_error_with_a_reason(monkeypatch):
    monkeypatch.setattr(ocr_letter, "engine", lambda: None)
    with pytest.raises(ocr_letter.LetterOcrError, match="no text recognition"):
        ocr_letter.read_pages([PAPER])


def test_one_failure_is_tried_again_two_are_reported(monkeypatch):
    calls = []

    def _flaky(images):
        calls.append(len(images))
        if len(calls) < 2:
            raise ocr_windows.WindowsOcrError("busy")
        return [_lay_out("正本：林大川君")]

    monkeypatch.setattr(ocr_letter, "engine", lambda: ocr_windows.ENGINE)
    monkeypatch.setattr(ocr_windows, "read_images", _flaky)
    assert ocr_letter.read_pages([PAPER]) == (["正本：林大川君"], "windows-ocr")

    def _broken(_images):
        raise ocr_windows.WindowsOcrError("Windows text recognition is not available")

    monkeypatch.setattr(ocr_windows, "read_images", _broken)
    with pytest.raises(ocr_letter.LetterOcrError, match="not available"):
        ocr_letter.read_pages([PAPER])


# --------------------------------------------------------------------------- #
# The process around the Windows recogniser
# --------------------------------------------------------------------------- #


def test_the_script_can_travel_as_one_argument():
    # -Command goes through the Windows command line: no double quotes, 32k cap.
    assert '"' not in ocr_windows._SCRIPT
    assert len(ocr_windows._SCRIPT) < 30_000


def test_the_picture_goes_in_through_stdin_only(monkeypatch):
    seen = {}

    def _run(args, **kw):
        seen.update(args=args, **kw)
        return subprocess.CompletedProcess(args, 0, "P\t0\t10\t10\nW\t0\t1\t2\t3\t4\t正\n".encode(), b"")

    monkeypatch.setattr(subprocess, "run", _run)
    pages = ocr_windows.read_images([b"PICTURE-BYTES"])
    assert pages[0].words == [OcrWord(0, 1, 2, 3, 4, "正")]
    assert b"UElDVFVSRS1CWVRFUw==" in seen["input"]
    assert not any("UElDVFVSRS1" in str(a) for a in seen["args"])
    assert seen["timeout"] > 0 and PureWindowsPath(seen["args"][0]).is_absolute()


@pytest.mark.parametrize(
    ("stdout", "says"),
    [("E language", "zh-Hant-TW"), ("E image", "could not be opened"), ("", "not available"), ("E size", "too large")],
)
def test_failures_have_a_reason(monkeypatch, stdout, says):
    monkeypatch.setattr(ocr_windows, "_run", lambda *_a: stdout)
    with pytest.raises(ocr_windows.WindowsOcrError, match=says):
        ocr_windows.read_images([b"x"])


def test_a_recogniser_that_hangs_is_stopped(monkeypatch):
    def _hang(args, **kw):
        raise subprocess.TimeoutExpired(args, kw["timeout"])

    monkeypatch.setattr(subprocess, "run", _hang)
    with pytest.raises(ocr_windows.WindowsOcrError, match="took longer"):
        ocr_windows.read_images([b"x"])


# --------------------------------------------------------------------------- #
# From paper to facts, for real (Windows with Traditional Chinese)
# --------------------------------------------------------------------------- #

LETTER = """經濟部智慧財產局
審查意見通知函

聯絡人：許文彥
聯絡電話：(02)27000001
受文者：林大川 君
發文日期：中華民國 115 年 11 月 7 日
速別：普通件

主旨：第 115999042 號專利申請案經審查有說明一所述情事，請於文到次日起 2 個月內提出申復說明或修正。屆期未申復說明或修正者，依專利法第 46 條第 2 項規定將不予專利，請查照。

說明：

一、本案經審查認為：

(一) 本案「可單手操作之省力夾具」，申請日為 114 年 9 月 16 日，其請求項共計 5 項，其中第 1 項為獨立項，其餘為附屬項，合先敘明。

(二) 本案請求項 1、2 有不符專利法第 22 條第 2 項之情形。引證一（TW209960021）已揭露以偏心凸輪帶動夾臂之快速夾具；引證二（TW209960034）已揭露於握把設置扭力彈簧以減少施力之構造。所屬技術領域中具有通常知識者，依引證一及引證二之組合即可輕易完成請求項 1、2 之發明，不具進步性。

(三) 本案請求項 4 有不符專利法第 26 條第 2 項之情形。請求項 4 記載「該定位銷」，惟於其所依附之請求項 1 中並未見有「定位銷」之先行詞，致使申請專利範圍不明確。

(四) 本案請求項 3、5，於現在時點並未發現不予專利理由，如有發現新的不予專利理由時，會再通知不予專利理由。

二、本案如有修正，應依專利法第 43 條之規定辦理。

三、檢送本案檢索報告 1 份。

正本：林大川 君"""
KAI = Path("C:/Windows/Fonts/kaiu.ttf")


def _printed():
    from PIL import Image, ImageDraw, ImageFont

    page = Image.new("RGB", (1654, 2339), (252, 251, 248))
    draw, font, y = ImageDraw.Draw(page), ImageFont.truetype(str(KAI), 34), 130
    for para in LETTER.splitlines():
        line = ""
        for token in re.findall(r"[0-9A-Za-z]+|.", para):
            if line and draw.textlength(line + token, font=font) > 1300 and token not in "，。、；：」）":
                draw.text((170, y), line, font=font, fill=(28, 28, 30))
                y, line = y + 50, token.lstrip()
            else:
                line += token
        draw.text((170, y), line, font=font, fill=(28, 28, 30))
        y += 50 if para else 24
    return page


def _photographed(page, *, angle=1.6, light=(150, 0.4), dim=1.0, turn=0, exif=False, quality=72) -> bytes:
    from PIL import Image, ImageEnhance, ImageFilter

    w, h = page.size
    desk = Image.new("RGB", (w + 270, h + 290), (120, 104, 88))
    desk.paste(page, (135, 145))
    shot = desk.rotate(angle, resample=Image.BICUBIC, fillcolor=(120, 104, 88))
    w, h = shot.size
    shot = shot.transform((w, h), Image.QUAD, (40, 10, 0, h - 20, w - 10, h, w - 70, 30), resample=Image.BICUBIC)
    shade = Image.linear_gradient("L").rotate(35).resize((w, h)).point(lambda v: int(light[0] + v * light[1]))
    shot = Image.composite(shot, Image.new("RGB", (w, h), (50, 45, 42)), shade)
    shot = ImageEnhance.Brightness(shot.filter(ImageFilter.GaussianBlur(1.1))).enhance(dim)
    options = {}
    if turn:
        shot = shot.rotate(turn, expand=True)
    if exif:
        options["exif"] = Image.Exif()
        options["exif"][0x0112] = 6
    out = io.BytesIO()
    shot.save(out, "JPEG", quality=quality, **options)
    return out.getvalue()


def _facts(text: str) -> dict:
    ex, _meta = explain.explain_oa(text)
    issued = extract_received_date(text, labelled_only=True)
    return {
        "issued": issued.date() if issued else None,
        "months": ex.stated_months,
        "kind": ex.notice_type,
        "challenged": ex.challenged_claims,
        "clear": ex.unchallenged_claims,
        "articles": [re.sub(r"\s", "", i.law or "") for i in ex.issues],
        "unexplained": len(ex.uncovered),
        "period_quote": bool(ex.period_quote),
    }


@pytest.mark.skipif(not ocr_windows.is_available() or not KAI.is_file(), reason="needs Windows OCR for zh-Hant-TW")
@pytest.mark.parametrize(
    "shot",
    [
        {},
        {"angle": 3.0},
        {"light": (95, 0.35), "dim": 0.6, "angle": -1.0, "quality": 60},
        {"turn": 90, "exif": True},
        {"turn": 90},
    ],
    ids=["phone", "three-degrees", "dim-room", "sideways-with-exif", "sideways"],
)
def test_the_rules_read_the_same_facts_from_a_photo(shot):
    pytest.importorskip("PIL")
    photo = reader.open_file(_photographed(_printed(), **shot), "image/jpeg").pages[0]
    texts, engine = ocr_letter.read_pages([photo.gray()])
    assert engine == "windows-ocr"
    assert _facts(texts[0]) == _facts(LETTER)
    assert _invented_stops(LETTER, texts[0]) == []
    assert len(texts[0].splitlines()) == len([p for p in LETTER.splitlines() if p])

    want, got = _bare(LETTER), _bare(texts[0])
    same = sum(b.size for b in SequenceMatcher(None, want, got, autojunk=False).get_matching_blocks())
    assert same / len(want) > 0.96


@pytest.mark.skipif(not ocr_windows.is_available() or not KAI.is_file(), reason="needs Windows OCR for zh-Hant-TW")
@pytest.mark.asyncio
async def test_a_scanned_pdf_of_two_pages_is_one_letter():
    """Cut the printed page in the middle of paragraph (二) and scan both halves."""
    pytest.importorskip("PIL")
    import fitz
    from PIL import Image

    from backend.gateway.main import _join_letter_pages

    page, doc = _printed(), fitz.open()
    cut = 1010
    for box in ((0, 0, page.width, cut), (0, cut, page.width, page.height)):
        sheet = Image.new("L", page.size, 252)
        sheet.paste(page.crop(box).convert("L"), (0, 100))
        png = io.BytesIO()
        sheet.save(png, "PNG")
        doc.new_page(width=595, height=842).insert_image(fitz.Rect(0, 0, 595, 842), stream=png.getvalue())
    result = await pdf_parser.extract_pdf_text(doc.tobytes(), security_level="confidential", local_only=True)
    assert result["ocr_pages"] == [0, 1] and result["ocr_engine"] == "windows-ocr"
    assert _facts(_join_letter_pages(result["pages"])) == _facts(LETTER)


@pytest.mark.asyncio
async def test_a_small_photo_is_read_with_a_warning(monkeypatch):
    monkeypatch.setattr(ocr_letter, "read_pages", lambda _grays: (["主旨：第115999042號"], "windows-ocr"))
    small = await pdf_parser.extract_photo_text(_jpeg(900, 1270), "image/jpeg")
    large = await pdf_parser.extract_photo_text(_jpeg(1700, 2300), "image/jpeg")
    assert any("small" in w for w in small["warnings"]) and large["warnings"] == []
    assert small["ocr_pages"] == [0] and small["usage"]["estimated_cost_usd"] == 0
