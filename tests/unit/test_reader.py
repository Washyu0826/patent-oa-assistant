"""Files from outside are opened in a process of their own that holds nothing worth taking."""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import time
import zipfile
import zlib
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from backend import reader
from backend.reader import DOCX, PDF, opener

ROOT = Path(__file__).resolve().parents[2]
ASK = json.dumps({"kind": "pdf", "pages": 1, "pictures": 0, "thin": 1})


def _pdf(*pages: str, size=(595, 842)) -> bytes:
    import fitz

    doc = fitz.open()
    for text in pages:
        doc.new_page(width=size[0], height=size[1]).insert_text((72, 72), text)
    data = doc.tobytes()
    doc.close()
    return data


def _docx(*paragraphs: str) -> bytes:
    from docx import Document

    doc, out = Document(), io.BytesIO()
    for text in paragraphs:
        doc.add_paragraph(text)
    doc.save(out)
    return out.getvalue()


def _photo(kind: str = "JPEG", size=(80, 60)) -> bytes:
    out = io.BytesIO()
    Image.new("L", size, 200).save(out, kind)
    return out.getvalue()


# --- what it is for ---------------------------------------------------------


def test_a_pdf_comes_back_as_text_and_its_scans_as_pixels():
    data = _pdf("Claim 1 is rejected over D1 in view of D2.", "", "")
    opened = reader.open_file(data, PDF, pages=3, pictures=1, thin=10, most=100)
    assert opened.total == 3
    assert [bool(p.text) for p in opened.pages] == [True, False, False]
    assert [bool(p.packed) for p in opened.pages] == [False, True, False]  # one picture was asked for
    gray = opened.pages[1].gray()
    assert gray.shape == pytest.approx((2339, 1653), abs=2) and gray.min() == 255  # an empty page is white


@pytest.mark.parametrize(
    ("side", "pixels"),
    [
        ((595, 842), (1653, 2339)),  # A4 at 200 dpi
        ((842, 1191), (2339, 3308)),  # A3 at 200 dpi
        ((2480, 3508), (2378, 3364)),  # an A4 scan at 300 dpi that declares its pixels as points
        ((14400, 14400), (2828, 2828)),  # the largest page a PDF may declare
    ],
)
def test_a_page_is_drawn_no_larger_than_a3(side, pixels):
    page = reader.open_file(_pdf("", size=side), PDF).pages[0]
    assert (page.width, page.height) == pytest.approx(pixels, abs=2)


def test_a_photo_and_a_word_file():
    assert reader.open_file(_photo(), "image/jpeg").pages[0].gray().shape == (60, 80)
    assert reader.open_file(_photo("PNG"), "image/png").pages[0].gray().shape == (60, 80)
    opened = reader.open_file(_docx("主旨：核駁理由", "", "說明："), DOCX)
    assert [p.text for p in opened.pages] == ["主旨：核駁理由", "說明："]


def _phone_photo(**how) -> bytes:
    """Held upright: the sensor's picture lies on its side, a note says so, and a second one follows."""
    out, notes = io.BytesIO(), Image.Exif()
    notes[0x0112] = 6
    picture = Image.new("RGB", (80, 60), "white")
    picture.save(out, "MPO", save_all=True, append_images=[picture], exif=notes, **how)
    return out.getvalue()


def test_a_photo_from_a_phone_stands_upright():
    assert reader.open_file(_phone_photo(), "image/jpeg").pages[0].gray().shape == (80, 60)


def _chinese_pdf() -> bytes:
    import fitz

    with fitz.open() as doc:
        doc.new_page().insert_text((72, 72), "本案請求項 1 不具進步性", fontname="china-t")
        return doc.tobytes()


def _word_table() -> bytes:
    from docx import Document

    doc, out = Document(), io.BytesIO()
    doc.add_table(1, 1).cell(0, 0).text = "請求項 1"
    doc.save(out)
    return out.getvalue()


def _png(mode: str, **how) -> bytes:
    out = io.BytesIO()
    Image.new(mode, (9, 9)).save(out, "PNG", **how)
    return out.getvalue()


# Does what the opener does and lists what is opened after the warm-up.
_LATE = """
import importlib.util, json, sys
spec = importlib.util.spec_from_file_location("opener", sys.argv[1])
opener = importlib.util.module_from_spec(spec)
spec.loader.exec_module(opener)
ask, late = json.loads(sys.argv[2]), []
files = [bytes.fromhex(line) for line in sys.stdin.read().split()]
opener._warm_up(ask)
sys.addaudithook(lambda event, args: late.append(f"{event} {args[0]}") if event in ("open", "import") else None)
for data in files:
    try:
        for _ in opener.OPENERS[ask["kind"]](data, ask):
            pass
    except opener.Refused:
        pass
print(*late, sep="\\n")
"""


@pytest.mark.parametrize("kind", ["pdf", "jpeg", "png", "docx"])
def test_nothing_is_opened_after_the_lock(kind):
    """On Linux the lock refuses it: there, no PDF with text and hardly a photo from a phone
    could be read, and Windows, which has no such lock, showed nothing."""
    files = {
        "pdf": [_pdf("Claim 1"), _pdf("Claim 1 is rejected over D1 in view of D2."), _chinese_pdf(), _pdf(""), b"%PDF-1.4"],
        "jpeg": [_photo(), _phone_photo(), _phone_photo(dpi=(300, 300), icc_profile=b"x" * 99), _photo()[:99]],
        "png": [_png("RGB"), _png("RGBA"), _png("P", transparency=0), _png("I;16"), _png("1"), _png("L", dpi=(9, 9)), b"\x89PNG"],
        "docx": [_docx("主旨"), _word_table(), b"PK"],
    }[kind]
    ask = json.dumps({"kind": kind, "pages": 1, "pictures": 1, "thin": 10})
    done = subprocess.run(
        [sys.executable, "-I", "-X", "utf8", "-c", _LATE, str(ROOT / "backend/reader/opener.py"), ask],
        input=" ".join(f.hex() for f in files),
        capture_output=True,
        text=True,
    )
    assert done.returncode == 0, done.stderr[-500:]
    assert done.stdout.strip() == ""


def test_a_document_longer_than_allowed_is_not_read():
    opened = reader.open_file(_pdf("a", "b", "c"), PDF, pages=3, most=2)
    assert (opened.total, opened.pages) == (3, [])


@pytest.mark.parametrize(
    ("data", "kind", "says"),
    [
        (b"hello", PDF, "not a valid PDF"),
        (b"", PDF, "not a valid PDF"),
        (b"hello", "image/jpeg", "not a JPEG or PNG"),
        (b"hello", DOCX, "not a valid DOCX"),
    ],
)
def test_a_file_that_is_something_else(data, kind, says):
    with pytest.raises(ValueError, match=says):
        reader.open_file(data, kind)


def test_a_locked_pdf():
    import fitz

    doc = fitz.open()
    doc.new_page()
    data = doc.tobytes(encryption=fitz.PDF_ENCRYPT_AES_256, owner_pw="a", user_pw="b")
    doc.close()
    with pytest.raises(PermissionError, match="password"):
        reader.open_file(data, PDF)


# --- what somebody who takes it over would find -------------------------------


def _probe(tmp_path: Path, body: str) -> Path:
    """A program in the reader's place: the file has taken it over."""
    program = tmp_path / "taken_over.py"
    program.write_text(
        "import importlib.util, json, os, sys\n"
        f"spec = importlib.util.spec_from_file_location('opener', {str(opener.__file__)!r})\n"
        "opener = importlib.util.module_from_spec(spec); spec.loader.exec_module(opener)\n"
        "sys.stdin.buffer.read()\n" + body,
        encoding="utf-8",
    )
    return program


def test_no_key_and_no_setting_is_in_its_reach(tmp_path, monkeypatch):
    monkeypatch.setenv("JWT_SECRET", "a-secret")
    monkeypatch.setenv("SOMETHING_NEW", "that nobody thought of")
    seen = json.loads(reader.run(b"", ASK, _probe(tmp_path, "print(json.dumps(dict(os.environ)))")))
    assert set(seen) <= {"SYSTEMROOT", "OPENBLAS_NUM_THREADS", "LC_CTYPE"}


def test_it_cannot_take_the_memory_or_start_a_program(tmp_path):
    body = """
import subprocess, socket
def can(what):
    try:
        what()
        return True
    except (OSError, MemoryError):
        return False
opener.lock(300 * 1024**2)
print(json.dumps({
    "a little memory": can(lambda: bytearray(20 * 1024**2)),
    "much memory": can(lambda: bytearray(2 * 1024**3)),
    "a program": can(lambda: subprocess.run([sys.executable, "-c", ""], check=True, capture_output=True)),
    "a file": can(lambda: open(sys.executable, "rb").close()),
    "a connection": can(lambda: socket.socket().close()),
}))
"""
    can = json.loads(reader.run(b"", ASK, _probe(tmp_path, body)))
    assert can["a little memory"]
    assert not can["much memory"] and not can["a program"]
    if sys.platform == "linux":
        assert not can["a file"] and not can["a connection"]


def test_a_file_that_never_ends_is_stopped(tmp_path, monkeypatch):
    monkeypatch.setattr(reader, "SECONDS", 1)
    alive = tmp_path / "alive"
    body = f"import time\nwhile True:\n    open({str(alive)!r}, 'w').write(str(time.time())); time.sleep(0.05)\n"
    started = time.monotonic()
    assert reader.run(b"", ASK, _probe(tmp_path, body)) == b""
    assert time.monotonic() - started < 6
    time.sleep(0.3)
    last = alive.read_text()
    time.sleep(0.5)
    assert alive.read_text() == last  # really gone, not only given up on


def test_an_endless_answer_is_cut_off(tmp_path, monkeypatch):
    monkeypatch.setattr(reader._capped, "__defaults__", (5 * 1024**2,))
    body = "while True: sys.stdout.buffer.write(b'x' * 100000)\n"
    with pytest.raises(ValueError, match="more than this program reads"):
        reader.run(b"", ASK, _probe(tmp_path, body))


def test_a_reader_that_falls_over_takes_nobody_with_it(tmp_path):
    answer = reader.run(b"x" * 5_000_000, ASK, _probe(tmp_path, "import os; os.abort()"))
    with pytest.raises(ValueError, match="could not be read"):
        reader.understand(answer, 1)


def test_a_small_word_file_that_unpacks_to_gigabytes():
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(_docx("a"))) as good, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as bad:
        for item in good.infolist():
            if item.filename != "word/document.xml":
                bad.writestr(item, good.read(item))
        with bad.open("word/document.xml", "w", force_zip64=True) as f:
            f.write(good.read("word/document.xml").split(b"<w:body>")[0] + b"<w:body>")
            for _ in range(1200):
                f.write(b"<w:p><w:r><w:t>" + b" " * 1024**2 + b"</w:t></w:r></w:p>")
            f.write(b"</w:body></w:document>")
    assert len(out.getvalue()) < 4_000_000
    with pytest.raises(ValueError):
        reader.open_file(out.getvalue(), DOCX)


# --- its answer is not believed either ----------------------------------------


@pytest.mark.parametrize(
    "answer",
    [
        b"",
        b'{"text": "a"}\n',  # no last line
        b"not json\n",
        b"[" * 100_000 + b"\n",
        b"[1]\n",
        b'{"something": 1}\n',
        b'{"total": 1e999}\n',
        b"\xff\xfe\n",
        b'{"text": ""}\n' * 150_000 + b'{"done": true}\n',
        b'{"text": "", "bytes": 4, "width": -2, "height": -2}\nabcd{"done": true}\n',
        b'{"text": "", "bytes": 4, "width": 100000, "height": 100000}\nabcd{"done": true}\n',
        b'{"text": "", "bytes": 1, "width": 1, "height": 1}\na' * 2 + b'{"done": true}\n',  # one was asked for
    ],
    ids=lambda answer: ascii(answer[:40]),
)
def test_an_answer_that_does_not_add_up_is_refused(answer):
    with pytest.raises(ValueError, match="could not be read"):
        reader.understand(answer, 1)


def test_a_picture_unpacks_to_the_promised_size_or_not_at_all():
    def answer(pixels: bytes) -> bytes:
        packed = zlib.compress(pixels)
        return b'{"text": "t", "width": 3, "height": 2, "bytes": %d}\n%s{"done": true}\n' % (len(packed), packed)

    page = reader.understand(answer(b"abcdef"), 1).pages[0]
    assert np.array_equal(page.gray(), np.frombuffer(b"abcdef", np.uint8).reshape(2, 3))
    assert reader.understand(answer(bytes(200_000_000)), 1).pages[0].gray().shape == (2, 3)  # only what fits
    for broken in (reader.understand(answer(b"abc"), 1).pages[0], page._replace(packed=b"no zlib"), reader.Page("")):
        with pytest.raises(ValueError, match="could not be read"):
            broken.gray()


# --- in a container of its own ------------------------------------------------


def test_the_service_gives_the_same_answer(monkeypatch):
    from fastapi.testclient import TestClient

    from backend.reader import main

    client = TestClient(main.app)
    monkeypatch.setattr(
        reader, "_ask_container", lambda _url, data, ask: client.post("/open", content=data, headers={"X-Ask": ask}).content
    )
    here, there = (reader.open_file(_photo(), "image/jpeg", url=url).pages[0] for url in ("", "http://reader:8012"))
    assert here == there and here.gray().shape == (60, 80)


def test_the_service_starts_without_any_setting():
    """Its container is given none, and so has none to lose."""
    code = "import sys, backend.reader.main; print('backend.shared.config' in sys.modules)"
    env = {k: os.environ[k] for k in ("SYSTEMROOT",) if k in os.environ}
    done = subprocess.run([sys.executable, "-X", "utf8", "-c", code], cwd=ROOT, env=env, capture_output=True, text=True)
    assert done.stdout.strip() == "False", done.stderr[-500:]
