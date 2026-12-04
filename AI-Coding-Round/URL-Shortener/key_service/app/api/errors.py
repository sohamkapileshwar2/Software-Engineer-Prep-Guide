"""Turns errors into one response shape: {"error": {"code": ..., "message": ...}}."""

import logging
from http import HTTPStatus

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from app.errors import NoKeyAvailable

logger = logging.getLogger(__name__)


def error_response(
    status: int, code: str, message: str, headers: dict[str, str] | None = None
) -> JSONResponse:
    return JSONResponse(
        {"error": {"code": code, "message": message}}, status_code=status, headers=headers
    )


def register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(NoKeyAvailable)
    def no_key_available(request: Request, error: NoKeyAvailable) -> JSONResponse:
        return error_response(503, "NO_KEY_AVAILABLE", "No key is available")

    # Raised by the framework, for example for an unknown path or method.
    @app.exception_handler(HTTPException)
    def http_error(request: Request, error: HTTPException) -> JSONResponse:
        code = HTTPStatus(error.status_code).name
        return error_response(error.status_code, code, str(error.detail), error.headers)

    @app.exception_handler(Exception)
    def unexpected_error(request: Request, error: Exception) -> JSONResponse:
        logger.error("Unexpected error", exc_info=error)
        return error_response(500, "INTERNAL_ERROR", "Unexpected error")
