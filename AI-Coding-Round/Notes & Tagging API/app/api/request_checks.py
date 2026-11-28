from collections.abc import Callable, Coroutine
from typing import Any

from fastapi import Request, Response
from fastapi.routing import APIRoute

from app.api.errors import PayloadTooLargeError, UnsupportedMediaTypeError

MAX_BODY_BYTES = 64 * 1024


class CheckedBodyRoute(APIRoute):
    """Checks the content type, then the size, before a request body is parsed."""

    def get_route_handler(self) -> Callable[[Request], Coroutine[Any, Any, Response]]:
        handle = super().get_route_handler()

        async def check_then_handle(request: Request) -> Response:
            if self.body_field is None:
                return await handle(request)

            _require_json_content_type(request)
            body = await _read_limited_body(request)

            # The body stream can be read only once, so replay it to the handler.
            async def replay_body() -> dict[str, Any]:
                return {"type": "http.request", "body": body, "more_body": False}

            return await handle(Request(request.scope, replay_body))

        return check_then_handle


def _require_json_content_type(request: Request) -> None:
    media_type = request.headers.get("content-type", "").split(";")[0].strip().lower()
    if media_type != "application/json":
        raise UnsupportedMediaTypeError


async def _read_limited_body(request: Request) -> bytes:
    # Count the bytes received, because Content-Length can be missing or wrong.
    body = bytearray()
    async for chunk in request.stream():
        body.extend(chunk)
        if len(body) > MAX_BODY_BYTES:
            raise PayloadTooLargeError
    return bytes(body)
