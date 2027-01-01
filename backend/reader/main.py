"""The reader as a service (:8012), for a container of its own.

It gets no settings, no key and no volume, and its network ends at the engine
(``compose.onehost.yml``). Every file still gets a process of its own, so one reader's file is
out of reach of the next one's.
"""

from __future__ import annotations

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.concurrency import run_in_threadpool

from backend import reader

MAX_FILE = 64 * 1024 * 1024  # the gateway stops at MAX_UPLOAD_MB; this only guards the memory
app = FastAPI(title="PatentMind file reader", docs_url=None, redoc_url=None, openapi_url=None)


@app.get("/livez")
async def livez():
    return {"ok": True}


@app.post("/open")
async def open_file(request: Request) -> Response:
    data = bytearray()
    async for chunk in request.stream():
        data += chunk
        if len(data) > MAX_FILE:
            raise HTTPException(413)
    answer = await run_in_threadpool(reader.run, bytes(data), request.headers["x-ask"])
    return Response(answer, media_type="application/octet-stream")
