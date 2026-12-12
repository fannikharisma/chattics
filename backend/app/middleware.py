"""One log line per request: method, path, status, duration, User and Tenant.

Never log bodies, tokens, keys or Query text (conventions §8). The User and
Tenant ids are put on ``request.state`` by ``auth``; this middleware only reads
them, so it adds no database work.
"""

import logging
import time

from starlette.types import ASGIApp, Message, Receive, Scope, Send

logger = logging.getLogger(__name__)

_DASH = "-"


class RequestLogMiddleware:
    """Pure-ASGI middleware: no extra task, no response buffering."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        started = time.perf_counter()
        status = 500

        async def send_status(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
            await send(message)

        try:
            await self.app(scope, receive, send_status)
        finally:
            state = scope.get("state") or {}
            logger.info(
                "%s %s -> %s (%.1f ms) user=%s tenant=%s",
                scope["method"],
                scope["path"],
                status,
                (time.perf_counter() - started) * 1000,
                state.get("user_id") or _DASH,
                state.get("tenant_id") or _DASH,
            )
