"""ASGI middleware: request id + one "request" log line per HTTP request.

Plain ASGI (not @app.middleware) because background tasks run inside the app call: the
request id is still set while a document is indexed or an analysis runs, so their logs carry
the id of the request that started them.
"""

import logging
import time
from typing import Any

from app.core.logging import new_request_id, request_id

logger = logging.getLogger("http")

Scope = dict[str, Any]


class RequestContextMiddleware:
    def __init__(self, app: Any) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Any, send: Any) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        headers = {k.decode().lower(): v.decode() for k, v in scope.get("headers", [])}
        rid = new_request_id(headers.get("x-request-id"))
        token = request_id.set(rid)
        started = time.perf_counter()
        status, responded_ms = 500, None

        async def send_with_id(message: dict[str, Any]) -> None:
            nonlocal status, responded_ms
            if message["type"] == "http.response.start":
                status = message["status"]
                message["headers"] = [*message.get("headers", []), (b"x-request-id", rid.encode())]
            elif message["type"] == "http.response.body" and not message.get("more_body"):
                responded_ms = round((time.perf_counter() - started) * 1000)
            await send(message)

        try:
            await self.app(scope, receive, send_with_id)
        finally:
            route = scope.get("route")
            # Route template (/documents/{doc_id}): aggregatable, and no ids in paths.
            path: str = getattr(route, "path", None) or scope["path"]
            logger.log(
                logging.DEBUG if path.startswith("/health") else logging.INFO,
                "request",
                extra={
                    "method": scope["method"],
                    "path": path,
                    "status": status,
                    "duration_ms": responded_ms,  # time to respond, not background work
                },
            )
            request_id.reset(token)
