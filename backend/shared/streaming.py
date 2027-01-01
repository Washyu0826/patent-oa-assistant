"""A streamed answer that ends when nobody reads it any more."""

from __future__ import annotations

from collections.abc import AsyncGenerator, Generator

from starlette.responses import StreamingResponse
from starlette.types import Receive, Scope, Send


class StopsWithTheReader(StreamingResponse):
    """Stops the work behind it when the reader closes the page.

    Since ASGI 2.4 Starlette waits for the server to say so, with an OSError out of
    ``send``. uvicorn announces 2.4 but drops what it cannot deliver without a word,
    so the model read a notice of 18 claims to its end, 93 seconds, for a reader who
    had left after the first line. Under 2.3 Starlette listens for the disconnect.

    A generator that blocks (the AI engine's) ends at its next ``yield``. Either
    kind is closed here, so that its ``finally`` runs now and not at some later
    garbage collection.
    """

    def __init__(self, content: Generator[str] | AsyncGenerator[str], **kw):
        super().__init__(content, **kw)
        self._content = content

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        listening = {**scope, "asgi": {**scope.get("asgi", {}), "spec_version": "2.3"}}
        try:
            await super().__call__(listening, receive, send)
        finally:
            if isinstance(self._content, AsyncGenerator):
                await self._content.aclose()
            else:
                self._content.close()
