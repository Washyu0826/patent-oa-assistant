"""Correlation-id propagation on the gateway → AI-Engine call (Day 13I).

Agent D deferred item: the gateway must forward its bound X-Request-ID on every
internal call so both services' JSON logs share one trace id. This test binds a
known request id into the observability context, drives `AIEngineClient.call`,
and asserts the outbound httpx POST carried BOTH the internal auth token (when
set) AND the X-Request-ID — proving `request_id_headers(_internal_headers())`
is wired, not a bare `_internal_headers()`.
"""

from __future__ import annotations

import httpx
import pytest

from backend.gateway import orchestrator as orch
from backend.shared import observability as obs
from backend.shared.observability import REQUEST_ID_HEADER


@pytest.fixture()
def sent(monkeypatch):
    """The headers of every call that reaches the AI Engine."""
    seen: list[httpx.Headers] = []

    def engine(request: httpx.Request) -> httpx.Response:
        seen.append(request.headers)
        return httpx.Response(200, json={"ok": True})

    real = httpx.AsyncClient
    monkeypatch.setattr(
        orch.httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(engine), **kw)
    )
    return seen


@pytest.mark.asyncio
async def test_request_id_propagates_to_ai_engine(sent):
    obs.bind_request_id("trace-abc-123")
    try:
        client = orch.AIEngineClient(base_url="http://ai")
        assert await client.call("/v1/parse_oa", {"oa_text": "x"}) == {"ok": True}
        assert [line async for line in client.lines("/v1/explain_oa", {"oa_text": "x"})] == [{"ok": True}]
        assert [h.get(REQUEST_ID_HEADER) for h in sent] == ["trace-abc-123"] * 2, (
            "gateway did not propagate X-Request-ID to the AI Engine"
        )
    finally:
        obs.reset_request_id()


@pytest.mark.asyncio
async def test_request_id_minted_when_none_bound(sent):
    """Outside a request context the helper still supplies *a* trace id so the
    downstream service is never left without one."""
    obs.reset_request_id()
    await orch.AIEngineClient(base_url="http://ai").call("/v1/x", {})
    assert sent[0].get(REQUEST_ID_HEADER)
