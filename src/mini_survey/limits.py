"""Request body ceiling.

FastAPI parses JSON before the route runs, so the limit has to sit in front of
the application as plain ASGI middleware: declared Content-Length is rejected
early, and the body is buffered only up to the ceiling, so a chunked upload
cannot grow memory without bound either.
"""

from __future__ import annotations

from starlette.responses import JSONResponse

from .errors import ErrorCode


class BodySizeLimitMiddleware:
    """Reject bodies larger than ``limit`` bytes with 413 PAYLOAD_TOO_LARGE."""

    def __init__(self, app, limit: int, code: str = ErrorCode.PAYLOAD_TOO_LARGE) -> None:
        self.app = app
        self.limit = limit
        self.code = code

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        declared = self._declared_length(scope)
        if declared is not None and declared > self.limit:
            await self._reject(scope, receive, send)
            return

        chunks: list[bytes] = []
        total = 0
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            body = message.get("body", b"")
            total += len(body)
            if total > self.limit:
                await self._reject(scope, receive, send)
                return
            chunks.append(body)
            if not message.get("more_body", False):
                break

        buffered = b"".join(chunks)
        delivered = False

        async def replay():
            nonlocal delivered
            if delivered:
                return {"type": "http.disconnect"}
            delivered = True
            return {"type": "http.request", "body": buffered, "more_body": False}

        await self.app(scope, replay, send)

    @staticmethod
    def _declared_length(scope) -> int | None:
        for name, value in scope.get("headers") or []:
            if name == b"content-length":
                try:
                    return int(value)
                except (TypeError, ValueError):
                    return None
        return None

    async def _reject(self, scope, receive, send) -> None:
        response = JSONResponse(
            status_code=413,
            content={
                "code": self.code,
                "message": "请求体超过上限，请精简答案后重试",
                "max_body_bytes": self.limit,
            },
        )
        await response(scope, receive, send)
