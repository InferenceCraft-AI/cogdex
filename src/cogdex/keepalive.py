"""Keep a slow request open in the Mac app.

The app's web view gives up on a request that has received nothing for 60 seconds
and reports "Load failed", while the work goes on. A setup download, reading a
folder again, or an answer on an older Mac can all take longer than that.

A request that asks for it is sent spaces, which JSON allows, until the reply is
ready. By then the status line has gone out, so the real one travels in the body.
"""

from __future__ import annotations

import asyncio
import json
import logging

from starlette.types import ASGIApp, Message, Receive, Scope, Send

logger = logging.getLogger(__name__)

HEADER = b"x-cogdex-wait"


class KeepAlive:
    def __init__(self, app: ASGIApp, first: float = 20.0, every: float = 15.0) -> None:
        self.app, self.first, self.every = app, first, every

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or HEADER not in dict(scope["headers"]):
            await self.app(scope, receive, send)
            return

        held: list[Message] = []

        async def hold(message: Message) -> None:
            held.append(message)

        work = asyncio.ensure_future(self.app(scope, receive, hold))
        try:
            done, _ = await asyncio.wait({work}, timeout=self.first)
            if done:
                work.result()
                for message in held:
                    await send(message)
                return
            await send({
                "type": "http.response.start",
                "status": 200,
                "headers": [(b"content-type", b"application/json")],
            })
            while not done:
                await send({"type": "http.response.body", "body": b" ", "more_body": True})
                done, _ = await asyncio.wait({work}, timeout=self.every)
            await send({"type": "http.response.body", "body": self._late(work, held)})
        finally:
            work.cancel()

    @staticmethod
    def _late(work: asyncio.Future, held: list[Message]) -> bytes:
        status, body = 500, None
        if work.exception():
            logger.error("A slow request failed", exc_info=work.exception())
        else:
            status = next(m["status"] for m in held if m["type"] == "http.response.start")
            text = b"".join(m.get("body", b"") for m in held if m["type"] == "http.response.body")
            body = json.loads(text) if text else None
        return json.dumps({"late_status": status, "late_body": body}).encode()
