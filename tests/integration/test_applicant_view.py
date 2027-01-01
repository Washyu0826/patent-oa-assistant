"""Applicant view through the real gateway: roles, routing, audit, upload.

The boundary that matters most here: an applicant account can be shown what a
notice says, but can never be given an AI-drafted reply — enforced by the
server, not by a missing button.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import re
import sqlite3
import typing

import httpx
import pytest
from pydantic import BaseModel

from backend.shared import config, metrics
from backend.shared.config import settings

NOTICE = """經濟部智慧財產局
審查意見通知函

受文者：林大川 君
發文日期：中華民國 115 年 12 月 7 日

主旨：第 115999042 號專利申請案經審查有說明一所述情事，請於文到次日起 2 個月內提出申復說明或修正。

一、本案經審查認為：

    (一) 本案「省力夾具」，申請日為 114 年 9 月 16 日，其請求項共計 3 項，合先敘明。

    (二) 本案請求項 1、2 有不符專利法第 22 條第 2 項之情形。依引證一及引證二之組合即可輕易完成請求項 1、2 之發明，不具進步性。

    (三) 本案其餘請求項於現在時點並未發現不予專利理由。
"""
CASE = "CASE-MY-001"


def _guest(client) -> dict:
    r = client.post("/v1/auth/guest")
    assert r.status_code == 200, r.text
    return r.json()


@pytest.fixture()
def lin_token(gateway_client, monkeypatch):
    monkeypatch.setattr(settings, "GUEST_ACCESS_ENABLED", True)
    return _guest(gateway_client)["token"]


# --------------------------------------------------------------------------- #
# Guest sessions
# --------------------------------------------------------------------------- #


def test_no_public_side_unless_switched_on(gateway_client, monkeypatch):
    monkeypatch.setattr(settings, "GUEST_ACCESS_ENABLED", False)
    assert gateway_client.post("/v1/auth/guest").status_code == 404


def test_every_guest_is_someone_else(gateway_client, monkeypatch):
    monkeypatch.setattr(settings, "GUEST_ACCESS_ENABLED", True)
    a, b = _guest(gateway_client), _guest(gateway_client)
    assert a["user_id"] != b["user_id"]
    assert {a["role"], b["role"]} == {"applicant"}
    assert a["tenant_id"] == b["tenant_id"] == "tenant_self"


def test_guest_registry_is_bounded(monkeypatch):
    from backend.gateway import auth

    monkeypatch.setattr(auth, "_MAX_GUESTS", 3)
    monkeypatch.setattr(auth, "_GUESTS", type(auth._GUESTS)())
    ids = [auth.register_guest().user_id for _ in range(5)]
    assert list(auth._GUESTS) == ids[-3:]
    assert auth._lookup_user(ids[0]) is None


def test_guest_activity_passes_the_auditors_chain_check(gateway_client, lin_token, patched_ai_engine):
    """Rows of an unregistered tenant are reported as tampering. Guests are a
    registered tenant — or the audit page turns red the first time one shows up."""
    assert _post(gateway_client, lin_token).status_code == 200
    dave = gateway_client.post(
        "/v1/auth/login", json={"user_id": "audit_dave", "password": "demo-audit_dave"}
    ).json()["token"]
    r = gateway_client.get("/v1/audit/verify?scope=global", headers={"Authorization": f"Bearer {dave}"})
    assert r.status_code == 200, r.text
    report = r.json()
    assert "unknown_tenant" not in report["by_tenant"]["tenant_self"]
    assert not report["by_tenant"]["tenant_self"]["broken"]


@pytest.mark.parametrize("path", ["/v1/cases", "/v1/audit/recent", "/v1/audit/verify", "/v1/admin/cases"])
def test_a_guest_sees_no_firm_data(gateway_client, lin_token, path):
    r = gateway_client.get(path, headers={"Authorization": f"Bearer {lin_token}"})
    assert r.status_code == 403, (path, r.status_code, r.text[:200])


_SEGMENT = {"segment_id": "s1", "text": "申請人說明如下。", "source": "attorney_edited", "accepted": True}
_FIRM_TOOLS = {
    "/v1/oa/export": {"case_id": CASE, "segments": [_SEGMENT], "attorney_signoff": True},
    "/v1/oa/export_response": {
        "case_id": CASE,
        "sections": [{"rejection_id": "rej-1", "heading": "請求項 1", "segments": [_SEGMENT]}],
        "attorney_signoff": True,
    },
    "/v1/redact": {"text": "測試", "case_id": CASE},
}


@pytest.mark.parametrize("path", list(_FIRM_TOOLS))
def test_a_guest_cannot_use_firm_tools(gateway_client, lin_token, path):
    """With a VALID body, on their own case: refused for the role alone."""
    r = gateway_client.post(
        path, headers={"Authorization": f"Bearer {lin_token}"}, json=_FIRM_TOOLS[path]
    )
    assert r.status_code == 403, (path, r.status_code, r.text[:300])


# --------------------------------------------------------------------------- #
# The letter
# --------------------------------------------------------------------------- #


def _post(client, token, **over):
    body = {
        "oa_text": NOTICE,
        "case_id": CASE,
        "target_patent_no": "TW115999042",
        "audience": "inventor",
        "service_date": "2026-12-09",
        **over,
    }
    return client.post("/v1/oa/analyze", headers={"Authorization": f"Bearer {token}"}, json=body)


def test_explains_the_letter_and_drafts_nothing(gateway_client, lin_token, patched_ai_engine):
    r = _post(gateway_client, lin_token)
    assert r.status_code == 200, r.text
    body = r.json()
    ex = body["plain_explanation"]
    assert ex["challenged_claims"] == [1, 2] and ex["unchallenged_claims"] == [3]
    assert ex["issues"] and ex["uncovered"] == []
    assert body["drafts"] == [] and body["related_prior_art"] == []


def test_deadline_rolls_over_the_lunar_new_year_and_shows_how(gateway_client, lin_token, patched_ai_engine):
    d = _post(gateway_client, lin_token).json()["deadline_summary"]
    assert d["statutory_deadline"].startswith("2027-02-11")
    assert d["period_last_day"] == "2027-02-09"
    assert [x["date"] for x in d["rest_days_skipped"]] == ["2027-02-09", "2027-02-10"]
    assert all(x["name"] for x in d["rest_days_skipped"])


@pytest.mark.parametrize("audience", ["attorney", None])
def test_applicant_can_never_get_an_ai_draft(gateway_client, lin_token, patched_ai_engine, audience):
    over = {"audience": audience} if audience else {}
    body = {"oa_text": NOTICE, "case_id": CASE, "target_patent_no": "TW115999042", **over}
    r = gateway_client.post(
        "/v1/oa/analyze", headers={"Authorization": f"Bearer {lin_token}"}, json=body
    )
    assert r.status_code == 403
    assert "plain-language" in r.json()["detail"]


def test_applicant_cannot_open_a_firm_case(gateway_client, lin_token, patched_ai_engine):
    assert _post(gateway_client, lin_token, case_id="CASE-2025-001").status_code == 403


def test_the_letter_is_routed_as_confidential(gateway_client, lin_token, monkeypatch, patched_ai_engine):
    from backend.ai_engine import explain

    seen = {}
    real = explain.Explainer

    def _spy(oa_text, security_level, **kw):
        seen.update(level=security_level, text=oa_text)
        return real(oa_text, security_level, **kw)

    monkeypatch.setattr(explain, "Explainer", _spy)
    assert _post(gateway_client, lin_token).status_code == 200
    assert seen["level"] == "confidential"
    assert "林大川" not in seen["text"]  # masked before it reached the engine


def test_one_audit_row_per_request_even_when_refused(gateway_client, lin_token, patched_ai_engine):
    def rows():
        with sqlite3.connect(config.AUDIT_DB_PATH) as c:
            return c.execute(
                "select count(*) from audit where user_id like 'guest-%' and endpoint = '/v1/oa/analyze'"
            ).fetchone()[0]

    before = rows()
    assert _post(gateway_client, lin_token).status_code == 200
    assert _post(gateway_client, lin_token, case_id="CASE-2025-001").status_code == 403
    assert rows() == before + 2


# --------------------------------------------------------------------------- #
# The same answer, sent while it is written
# --------------------------------------------------------------------------- #

TWO = NOTICE.replace("共計 3 項", "共計 4 項").replace(
    "    (三) 本案其餘請求項",
    "    (三) 本案請求項 4 有不符專利法第 26 條第 2 項之情形。請求項 4 記載「該定位銷」，"
    "惟於請求項 1 中並未見有「定位銷」之先行詞，致使申請專利範圍不明確。\n\n    (四) 本案其餘請求項",
)


def _explain(client, token, **over):
    body = {
        "oa_text": TWO,
        "case_id": CASE,
        "target_patent_no": "TW115999042",
        "service_date": "2026-12-09",
        **over,
    }
    return client.post("/v1/oa/explain", headers={"Authorization": f"Bearer {token}"}, json=body)


def _live(client, token, **over) -> tuple[int, list[dict]]:
    r = _explain(client, token, **over)
    return r.status_code, [json.loads(line) for line in r.text.splitlines()]


def _audit_rows() -> list[tuple]:
    with sqlite3.connect(config.AUDIT_DB_PATH) as c:
        return c.execute(
            "select model_used, prompt_tokens, policy_decisions from audit "
            "where endpoint = '/v1/oa/explain' order by timestamp_utc"
        ).fetchall()


def test_the_date_and_the_notice_come_before_the_model(gateway_client, lin_token, patched_ai_engine):
    status, lines = _live(gateway_client, lin_token)
    assert status == 200
    first, *later, done = lines
    ex = first["plain_explanation"]
    assert first["deadline_summary"]["statutory_deadline"].startswith("2027-02-11")
    assert [o["claims"] for o in ex["objections"]] == [[1, 2], [4]]
    assert (ex["asked"], ex["issues"], ex["uncovered"]) == (0, [], [])
    assert [t["asked"] for t in ex["tables"]] == [False]
    grown = [step["plain_explanation"] for step in later]
    steps = [(x["asked"], len(x["issues"]), sum(t["asked"] for t in x["tables"])) for x in grown]
    assert steps == sorted(steps)
    assert (steps[0], steps[-1]) == ((0, 0, 0), (2, 2, 1))  # its turn has come; everything
    # The sentences first, then what the examiner compares.
    assert all(sentences == 2 for _asked, sentences, tables in steps if tables)
    assert done == {"done": True}


def test_a_masked_name_comes_back_in_every_field():
    """Filled from the model's own list of fields, so a field that somebody adds is asked about too."""
    from backend.gateway.orchestrator import in_every_text
    from backend.shared.models import PlainExplanation

    masked, kinds = "[PERSON_1A2B3C4D]", set()

    def filled(model: type[BaseModel]) -> dict:
        out = {}
        for name, field in model.model_fields.items():
            kind = str(field.annotation)
            inner = next((a for a in (field.annotation, *typing.get_args(field.annotation)) if isinstance(a, type)), None)
            if inner and issubclass(inner, BaseModel):
                out[name] = [filled(inner)]
            elif kind in ("<class 'str'>", "str | None", "list[str]"):
                out[name] = [masked] if kind == "list[str]" else masked
                kinds.add(f"{model.__name__}.{name}")
            elif field.is_required():
                out[name] = 1
        return out

    page = PlainExplanation(**filled(PlainExplanation))
    assert {"SentenceToRead.quote", "DocumentSays.quote", "PlainIssue.plain", "Objection.why_combined"} <= kinds
    assert page.model_dump_json().count(masked) >= len(kinds)
    shown = in_every_text(page, lambda text: text.replace(masked, "林大川")).model_dump_json()
    assert masked not in shown and shown.count("林大川") >= len(kinds)


def test_a_proxy_neither_holds_the_lines_back_nor_keeps_them(gateway_client, lin_token, patched_ai_engine):
    headers = _explain(gateway_client, lin_token).headers
    assert (headers["x-accel-buffering"], headers["cache-control"]) == ("no", "no-store")


def test_the_last_line_is_what_analyze_answers(gateway_client, lin_token, patched_ai_engine):
    _, (first, *_, last, _done) = _live(gateway_client, lin_token)
    put_together = {**first["plain_explanation"], **last["plain_explanation"]}
    whole = _post(gateway_client, lin_token, oa_text=TWO).json()
    assert put_together == whole["plain_explanation"]


def test_names_come_back_in_every_line(gateway_client, lin_token, patched_ai_engine):
    text = TWO.replace("依引證一及引證二", "申請人林大川先生之夾具，依引證一及引證二")
    _, lines = _live(gateway_client, lin_token, oa_text=text)
    assert "林大川" in lines[0]["plain_explanation"]["objections"][0]["text"]
    assert "[PERSON" not in json.dumps(lines, ensure_ascii=False)


def test_a_full_line_still_gives_the_date_and_the_notice(gateway_client, lin_token, patched_ai_engine, monkeypatch):
    from backend.ai_engine import model_queue

    monkeypatch.setattr(model_queue, "LINE", model_queue.ModelLine(room=0))
    status, (first, turned_away, done) = _live(gateway_client, lin_token)
    assert status == 200 and done == {"done": True}
    assert first["deadline_summary"]["statutory_deadline"].startswith("2027-02-11")
    assert turned_away["plain_explanation"]["busy"] is True
    assert turned_away["plain_explanation"]["unanswered"] == len(first["plain_explanation"]["objections"]) == 2


def test_the_engine_learns_which_notices_are_one_readers_but_not_whose(
    gateway_client, lin_token, patched_ai_engine, monkeypatch
):
    from backend.ai_engine import model_queue

    seen = []

    class _Line(model_queue.ModelLine):
        def join(self, reader: str, *questions):
            seen.append(reader)
            return super().join(reader, *questions)

    monkeypatch.setattr(model_queue, "LINE", _Line())
    for _ in range(2):
        assert _live(gateway_client, lin_token)[0] == 200
    assert seen[0] == seen[1]
    # Never a digit: the egress guard would take a run of them for a phone number.
    assert re.fullmatch(r"[a-z]{24}", seen[0])


def test_one_audit_row_however_the_live_answer_ends(gateway_client, lin_token, patched_ai_engine, monkeypatch):
    from backend.gateway import main

    before = len(_audit_rows())
    assert _live(gateway_client, lin_token)[0] == 200
    assert _live(gateway_client, lin_token, case_id="CASE-2025-001")[0] == 403

    real = main.explain_steps

    async def _breaks_off(*a, **kw):
        yield await anext(real(*a, **kw))
        raise httpx.ReadError("the engine died")

    monkeypatch.setattr(main, "explain_steps", _breaks_off)
    status, lines = _live(gateway_client, lin_token)
    assert status == 200 and "error" in lines[-1] and "done" not in lines[-1]
    assert lines[0]["deadline_summary"]["statutory_deadline"]  # what was sent stays

    rows = _audit_rows()[before:]
    assert [json.loads(r[2])["error"] for r in rows] == [False, True, True]


@pytest.mark.asyncio
async def test_a_reader_who_leaves_half_way_is_audited_and_charged(
    gateway_client, gateway_app, lin_token, patched_ai_engine, monkeypatch
):
    from backend.gateway import main

    settled = []
    monkeypatch.setattr(main.rate_limit, "record_usage", lambda user, **kw: settled.append(kw))
    before = len(_audit_rows())
    real, left = main.explain_steps, asyncio.Event()

    async def _slow(*a, **kw):
        async with contextlib.aclosing(real(*a, **kw)) as steps:
            async for step in steps:
                yield step
                await asyncio.sleep(60)  # the model is still writing

    monkeypatch.setattr(main, "explain_steps", _slow)
    body = json.dumps({"oa_text": TWO, "case_id": CASE, "target_patent_no": "TW115999042"}).encode()
    messages = iter([{"type": "http.request", "body": body, "more_body": False}])

    async def receive():
        if message := next(messages, None):
            return message
        await left.wait()
        return {"type": "http.disconnect"}

    async def send(message):
        if message["type"] == "http.response.body" and message.get("body"):
            left.set()

    headers = {"authorization": f"Bearer {lin_token}", "content-type": "application/json", "host": "testserver"}
    scope = {
        "type": "http",
        "asgi": {"version": "3.0", "spec_version": "2.4"},  # as uvicorn announces it
        "http_version": "1.1",
        "method": "POST",
        "scheme": "http",
        "path": "/v1/oa/explain",
        "raw_path": b"/v1/oa/explain",
        "query_string": b"",
        "root_path": "",
        "headers": [(k.encode(), v.encode()) for k, v in headers.items()],
        "client": ("testclient", 1),
        "server": ("testserver", 80),
    }
    with contextlib.suppress(asyncio.CancelledError):
        await asyncio.wait_for(gateway_app(scope, receive, send), timeout=20)
    await asyncio.sleep(0.3)  # the two jobs run in worker threads
    rows = _audit_rows()[before:]
    assert [json.loads(r[2])["error"] for r in rows] == [True]
    assert len(settled) == 1 and settled[0]["reserved_tokens"] > 0


@pytest.mark.parametrize("running", [True, False])
def test_a_reply_without_the_model_is_not_counted_as_an_analysis(
    gateway_client, lin_token, patched_ai_engine, monkeypatch, running
):
    from backend.ai_engine import oa_analyzer
    from backend.ai_engine.llm_client import LocalModelError

    def refused(**_kw):
        raise LocalModelError("not running")

    if not running:
        monkeypatch.setattr(oa_analyzer, "_guarded_chat", refused)
    before = metrics.OA_ANALYZED.get({"tenant": "tenant_self"})
    status, lines = _live(gateway_client, lin_token)
    assert status == 200 and lines[-1] == {"done": True}
    assert lines[0]["deadline_summary"]["statutory_deadline"]  # what needs no model is there
    assert metrics.OA_ANALYZED.get({"tenant": "tenant_self"}) - before == int(running)


def test_no_draft_can_be_asked_for_on_the_live_path(gateway_client, lin_token, patched_ai_engine):
    status, lines = _live(gateway_client, lin_token, audience="attorney")
    assert status == 200
    assert lines[0]["drafts"] == [] and lines[-2]["plain_explanation"]["issues"]


def test_what_was_reserved_is_settled(gateway_client, lin_token, patched_ai_engine, monkeypatch):
    from backend.gateway import main, rate_limit

    settled = []
    monkeypatch.setattr(
        main.rate_limit, "record_usage", lambda user, *a, **kw: settled.append((a, kw)) or None
    )
    _live(gateway_client, lin_token)
    _live(gateway_client, lin_token, case_id="CASE-2025-001")  # refused before anything was reserved
    assert len(settled) == 1
    assert settled[0][1]["prompt_tokens"] > 0 and settled[0][1]["reserved_tokens"] > 0
    assert rate_limit is main.rate_limit


def test_attorney_analysis_is_unchanged(gateway_client, alice_token, patched_ai_engine):
    r = gateway_client.post(
        "/v1/oa/analyze",
        headers={"Authorization": f"Bearer {alice_token}"},
        json={"oa_text": NOTICE, "case_id": "CASE-2025-001", "target_patent_no": "TW209900000"},
    )
    assert r.status_code == 200, r.text
    assert r.json()["drafts"] and r.json()["plain_explanation"] is None


# --------------------------------------------------------------------------- #
# Upload: read on this machine, or not at all
# --------------------------------------------------------------------------- #


def _pdf(text: str | None) -> bytes:
    import fitz

    doc = fitz.open()
    page = doc.new_page()
    if text:
        page.insert_text((72, 72), text, fontname="china-t", fontsize=11)
    else:
        pix = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 80, 80))
        pix.clear_with(200)
        page.insert_image(fitz.Rect(0, 0, 400, 400), pixmap=pix)
    return doc.tobytes()


def _photo(width: int = 80, height: int = 60) -> bytes:
    import fitz

    pix = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, width, height))
    pix.clear_with(235)
    return pix.tobytes("jpeg")


PAPER = [(_pdf(None), "application/pdf"), (_photo(), "image/jpeg")]


def _upload(client, token, data, mime="application/pdf", name="letter"):
    return client.post(
        "/v1/oa/upload",
        headers={"Authorization": f"Bearer {token}", "X-Case-Id": CASE},
        files={"file": (name, data, mime)},
    )


@pytest.fixture()
def no_cloud(monkeypatch):
    """The page router that can end at a cloud model, and the cloud call itself,
    must never run for an applicant — even with the settings that allow them."""
    from backend.ai_engine import llm_client, pdf_parser

    async def _boom(*_a, **_k):
        raise AssertionError("an applicant's page reached a path that can leave this machine")

    monkeypatch.setattr(pdf_parser, "_ocr_page", _boom)
    monkeypatch.setattr(llm_client, "vision_ocr", _boom)
    monkeypatch.setattr(settings, "OCR_BACKEND", "vision")


@pytest.fixture()
def reader(monkeypatch):
    """A recogniser on this machine that reads every page as NOTICE."""
    from backend.ai_engine import ocr_letter

    seen = []

    def _read_pages(grays):
        seen.append(len(grays))
        return [NOTICE] * len(grays), "windows-ocr"

    monkeypatch.setattr(ocr_letter, "read_pages", _read_pages)
    return seen


@pytest.fixture()
def no_reader(monkeypatch):
    from backend.ai_engine import ocr_letter

    monkeypatch.setattr(ocr_letter, "engine", lambda: None)


def test_applicant_can_upload_a_text_pdf(gateway_client, lin_token, patched_ai_engine, no_cloud, no_reader):
    r = _upload(gateway_client, lin_token, _pdf("審查意見通知函 請於文到次日起 2 個月內提出申復說明，屆期未申復者不予專利。"))
    assert r.status_code == 200, r.text
    assert "審查意見通知函" in r.json()["extracted_text"]
    assert r.json()["source"] == "text"


@pytest.mark.parametrize(("data", "mime"), PAPER, ids=["scan", "photo"])
def test_without_a_reader_the_page_stays_empty_and_says_so(
    gateway_client, lin_token, patched_ai_engine, no_cloud, no_reader, data, mime
):
    """The page then asks the applicant to paste the text."""
    r = _upload(gateway_client, lin_token, data, mime)
    assert r.status_code == 200, r.text
    assert r.json()["extracted_text"].strip() == ""
    assert any("no text recognition" in w for w in r.json()["warnings"])


@pytest.mark.parametrize(("data", "mime"), PAPER, ids=["scan", "photo"])
def test_paper_is_read_here_and_gives_the_same_answer_as_pasted_text(
    gateway_client, lin_token, patched_ai_engine, no_cloud, reader, data, mime
):
    r = _upload(gateway_client, lin_token, data, mime)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["source"] == "ocr" and reader == [1]
    assert body["cost_meta"]["estimated_cost_usd"] == 0
    assert "page break" not in body["extracted_text"]
    pasted, photographed = (
        _post(gateway_client, lin_token, oa_text=t).json() for t in (NOTICE, body["extracted_text"])
    )
    assert photographed["deadline_summary"]["statutory_deadline"] == pasted["deadline_summary"]["statutory_deadline"]
    assert photographed["plain_explanation"]["challenged_claims"] == [1, 2]


def test_the_audit_row_names_the_reader_on_this_machine(
    gateway_client, lin_token, patched_ai_engine, no_cloud, reader
):
    assert _upload(gateway_client, lin_token, _photo(), "image/jpeg").status_code == 200
    with sqlite3.connect(config.AUDIT_DB_PATH) as c:
        model = c.execute(
            "select model_used from audit where endpoint = '/v1/oa/upload' order by timestamp_utc desc limit 1"
        ).fetchone()[0]
    assert model == "windows-ocr"


@pytest.mark.parametrize(
    "mime",
    ["application/vnd.openxmlformats-officedocument.wordprocessingml.document", "image/heic", "image/svg+xml"],
)
def test_other_formats_are_refused(gateway_client, lin_token, patched_ai_engine, mime):
    assert _upload(gateway_client, lin_token, b"PK", mime).status_code == 415


def test_a_file_that_is_no_photo_is_refused(gateway_client, lin_token, patched_ai_engine):
    assert _upload(gateway_client, lin_token, b"GIF89a....", "image/png").status_code == 400
    assert _upload(gateway_client, lin_token, _photo()[:40], "image/jpeg").status_code == 400


def test_photos_are_for_applicants_only(gateway_client, alice_token, patched_ai_engine):
    """A firm's upload may use the cloud router; a picture must not slip into it."""
    r = gateway_client.post(
        "/v1/oa/upload",
        headers={"Authorization": f"Bearer {alice_token}", "X-Case-Id": "CASE-2025-001"},
        files={"file": ("letter.jpg", _photo(), "image/jpeg")},
    )
    assert r.status_code == 415


def test_a_sentence_that_runs_over_the_page_stays_whole():
    from backend.gateway.main import _join_letter_pages

    pages = ["\n第 1 頁，共 2 頁\n(二) 本案請求項 1 有不符\n", "專利法第 22 條第 2 項之情形。\n- 2 -", "三、檢送報告。"]
    assert _join_letter_pages(pages) == (
        "(二) 本案請求項 1 有不符\n專利法第 22 條第 2 項之情形。\n\n三、檢送報告。"
    )


# --------------------------------------------------------------------------- #
# Nothing of the letter is kept
# --------------------------------------------------------------------------- #

TRACES = {
    "name": "祁慕瀾",
    "phone": "0912-345-987",
    "address": "臺南市安南區留痕路 88 號",
    "email": "mulan.trace@example.org",
    "invention": "留痕測試用摺疊傘架",
}
TRACED = f"""經濟部智慧財產局
審查意見通知函

受文者：{TRACES["name"]} 君
地址：{TRACES["address"]}
電子郵件：{TRACES["email"]}
發文日期：中華民國 115 年 12 月 7 日

主旨：第 115999042 號專利申請案經審查有說明一所述情事，請於文到次日起 2 個月內提出申復說明或修正。

一、本案經審查認為：

    (一) 本案「{TRACES["invention"]}」，申請日為 114 年 9 月 16 日，其請求項共計 3 項，合先敘明。

    (二) 本案請求項 1、2 有不符專利法第 22 條第 2 項之情形。申請人（{TRACES["name"]} 君，電話 {TRACES["phone"]}）之說明尚不足採，依引證一及引證二之組合即可輕易完成請求項 1、2 之發明，不具進步性。
"""


def _everything_on_disk() -> bytes:
    from pathlib import Path

    stores = (config.AUDIT_DB_PATH, config.MAPPING_DB_PATH, config.CASE_SUMMARY_DB_PATH, config.AUDIT_OUTBOX_PATH)
    files = {f for s in stores for f in Path(s).parent.glob(Path(s).name + "*") if f.is_file()}
    assert files  # the audit row at least
    return b"".join(f.read_bytes() for f in files)


def _rows_about_guests(path, table: str) -> int:
    with sqlite3.connect(path) as c:
        if not c.execute("select 1 from sqlite_master where name = ?", (table,)).fetchone():
            return 0
        return c.execute(f"select count(*) from {table} where tenant_id = 'tenant_self'").fetchone()[0]


def test_nothing_of_the_letter_is_kept(gateway_client, lin_token, patched_ai_engine, no_cloud, reader, monkeypatch, caplog):
    import json
    import logging

    caplog.set_level(logging.INFO)

    from backend.ai_engine import ocr_letter
    from backend.gateway import cache

    monkeypatch.setattr(ocr_letter, "read_pages", lambda grays: ([TRACED] * len(grays), "windows-ocr"))
    # People name their files after themselves and their invention.
    uploaded = _upload(gateway_client, lin_token, _photo(), "image/jpeg", TRACES["name"] + ".jpg").json()["extracted_text"]
    assert uploaded.strip() == TRACED.strip()
    answers = [_post(gateway_client, lin_token, oa_text=uploaded).json() for _ in range(2)]

    # The person asking gets their own words back, names and all ...
    for answer in answers:
        quote = answer["plain_explanation"]["issues"][0]["quote"]
        assert TRACES["name"] in quote and TRACES["phone"] in quote
        assert answer["cost_meta"]["cache_hit"] is False  # asked again, read again
    # ... and nobody else keeps them, in clear or encrypted.
    disk = _everything_on_disk()
    for what, trace in TRACES.items():
        for form in (trace, trace.replace(" ", "")):
            assert form.encode("utf-8") not in disk, what
            assert form.encode("utf-16-le") not in disk, what
            assert form not in caplog.text, what
    assert _rows_about_guests(config.MAPPING_DB_PATH, "mappings") == 0
    assert _rows_about_guests(config.CASE_SUMMARY_DB_PATH, "case_summaries") == 0
    held = getattr(cache._cache, "_data", {})
    assert not [k for k, e in held.items() if e.tenant == "tenant_self"]
    assert not any(t in json.dumps(repr(held), ensure_ascii=False) for t in TRACES.values())


def test_a_firms_letter_is_still_mapped_and_cached(gateway_client, alice_token, patched_ai_engine):
    """The applicant's rule must not quietly become everybody's."""
    from backend.gateway import masking

    body = {"oa_text": TRACED + "\n（所內測試）", "case_id": "CASE-2025-001", "target_patent_no": "TW209900000"}
    headers = {"Authorization": f"Bearer {alice_token}"}
    first, second = (gateway_client.post("/v1/oa/analyze", headers=headers, json=body).json() for _ in range(2))
    assert (first["cost_meta"]["cache_hit"], second["cost_meta"]["cache_hit"]) == (False, True)
    masked, _rules = masking.redact(TRACES["phone"], "tenant_a")
    assert masking._store.get_original("tenant_a", masked) == TRACES["phone"]


def test_two_guests_cannot_unmask_each_other():
    from backend.gateway import masking

    mine, theirs = {}, {}
    text, _ = masking.redact(f"聯絡電話：{TRACES['phone']}", "tenant_self", vault=mine)
    masking.redact("聯絡電話：0987-654-321", "tenant_self", vault=theirs)
    assert TRACES["phone"] in masking.unmask(text, "tenant_self", vault=mine)
    assert TRACES["phone"] not in masking.unmask(text, "tenant_self", vault=theirs)
    assert TRACES["phone"] not in masking.unmask(text, "tenant_self")


def test_an_uploaded_photo_never_touches_the_disk(
    gateway_client, lin_token, patched_ai_engine, no_cloud, reader, monkeypatch
):
    """Starlette moves an upload over 1 MB to a temporary file unless told not to."""
    import tempfile

    def _spill(*_a, **_k):
        raise AssertionError("the upload was written to a temporary file")

    monkeypatch.setattr(tempfile.SpooledTemporaryFile, "rollover", _spill)
    # A JPEG reader stops at the end marker; what follows only adds weight.
    big = _photo() + bytes(3 * 1024 * 1024)
    assert _upload(gateway_client, lin_token, big, "image/jpeg").status_code == 200


# --------------------------------------------------------------------------- #
# A PDF whose digits come out one by one ("1 1 5 年"), all the way through
# --------------------------------------------------------------------------- #


def _notice_pdf() -> bytes:
    """NOTICE set in a CJK font, as many real letters are."""
    import fitz

    doc = fitz.open()
    page = doc.new_page()
    rect = fitz.Rect(40, 40, 560, 800)
    assert page.insert_textbox(rect, NOTICE, fontname="china-t", fontsize=10) > 0
    return doc.tobytes()


def test_an_uploaded_pdf_gives_the_same_answer_as_pasted_text(
    gateway_client, lin_token, patched_ai_engine, no_cloud, no_reader
):
    import fitz

    pdf = _notice_pdf()
    raw = fitz.open(stream=pdf, filetype="pdf")[0].get_text()
    assert "1 1 5" in raw  # the artefact is really there

    text = _upload(gateway_client, lin_token, pdf).json()["extracted_text"]
    assert "115 年 12 月 7 日" in text and "115999042" in text

    pasted = _post(gateway_client, lin_token).json()
    uploaded = _post(gateway_client, lin_token, oa_text=text).json()
    for key in ("statutory_deadline", "start_date", "start_date_basis", "mailing_date"):
        assert uploaded["deadline_summary"][key] == pasted["deadline_summary"][key], key
    for key in ("challenged_claims", "unchallenged_claims", "stated_months"):
        assert uploaded["plain_explanation"][key] == pasted["plain_explanation"][key], key
    # The quoted period starts at the sentence, not at the letterhead.
    assert uploaded["plain_explanation"]["period_quote"].startswith("主旨")


NO_DATE = NOTICE.replace("發文日期：中華民國 115 年 12 月 7 日\n", "")


def test_the_service_date_wins_when_the_letter_shows_no_date(gateway_client, lin_token, patched_ai_engine):
    """The date the applicant typed used to lose against "today"."""
    d = _post(gateway_client, lin_token, oa_text=NO_DATE).json()["deadline_summary"]
    assert (d["start_date"], d["start_date_basis"]) == ("2026-12-09", "service_date")
    assert d["statutory_deadline"].startswith("2027-02-11")


def test_no_date_at_all_gives_no_deadline(gateway_client, lin_token, patched_ai_engine):
    body = _post(gateway_client, lin_token, oa_text=NO_DATE, service_date=None).json()
    d = body["deadline_summary"]
    assert d["statutory_deadline"] is None and d["start_date_basis"] == "unknown"
    assert body["plain_explanation"]["issues"]  # the explanation does not depend on it


def test_another_date_in_the_letter_is_not_taken_for_the_issue_date(
    gateway_client, lin_token, patched_ai_engine
):
    text = NO_DATE.replace("依引證一及引證二", "依引證一（2019 年 5 月 12 日公開）及引證二")
    d = _post(gateway_client, lin_token, oa_text=text, service_date=None).json()["deadline_summary"]
    assert d["statutory_deadline"] is None


def test_a_firm_analysis_without_a_date_is_stored_without_one(gateway_client, alice_token, patched_ai_engine):
    headers = {"Authorization": f"Bearer {alice_token}"}
    body = {"oa_text": NO_DATE, "case_id": "CASE-2025-001", "target_patent_no": "TW115999042"}
    r = gateway_client.post("/v1/oa/analyze", headers=headers, json=body)
    assert r.status_code == 200, r.text
    assert r.json()["deadline_summary"]["statutory_deadline"] is None
    cases = gateway_client.get("/v1/cases", headers=headers).json()["cases"]
    mine = next(c for c in cases if c["case_id"] == "CASE-2025-001")
    assert mine["last_analysis"]["statutory_deadline"] is None
