"""Turns errors into one response shape: {"error": {"code": ..., "message": ...}}."""

import logging
from http import HTTPStatus

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from app.errors import (
    InvalidLongUrl,
    InvalidRequest,
    KeyServiceError,
    RedirectUnavailable,
    ShortCodeUnavailable,
    UrlListUnavailable,
    UrlNotFound,
    UrlStoreUnavailable,
)

logger = logging.getLogger(__name__)


def error_response(
    status: int, code: str, message: str, headers: dict[str, str] | None = None
) -> JSONResponse:
    return JSONResponse(
        {"error": {"code": code, "message": message}}, status_code=status, headers=headers
    )


def register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(InvalidRequest)
    def invalid_request(request: Request, error: InvalidRequest) -> JSONResponse:
        return error_response(400, "INVALID_REQUEST", str(error))

    # The framework's own validation of the body.
    @app.exception_handler(RequestValidationError)
    def invalid_body(request: Request, error: RequestValidationError) -> JSONResponse:
        first = error.errors()[0]
        field = ".".join(str(part) for part in first["loc"])
        return error_response(400, "INVALID_REQUEST", f"{field}: {first['msg']}")

    @app.exception_handler(InvalidLongUrl)
    def invalid_long_url(request: Request, error: InvalidLongUrl) -> JSONResponse:
        return error_response(400, "INVALID_URL", str(error))

    @app.exception_handler(KeyServiceError)
    @app.exception_handler(ShortCodeUnavailable)
    @app.exception_handler(UrlStoreUnavailable)
    def unavailable(request: Request, error: Exception) -> JSONResponse:
        logger.error("Could not create a short URL", exc_info=error)
        return error_response(
            503, "SERVICE_UNAVAILABLE", "Could not create a short URL. Try again later"
        )

    @app.exception_handler(UrlNotFound)
    def url_not_found(request: Request, error: UrlNotFound) -> JSONResponse:
        return error_response(404, "NOT_FOUND", "No URL exists for this short code")

    @app.exception_handler(RedirectUnavailable)
    def redirect_unavailable(request: Request, error: RedirectUnavailable) -> JSONResponse:
        logger.error("Could not look up a short code", exc_info=error)
        return error_response(
            503, "SERVICE_UNAVAILABLE", "Could not look up the URL. Try again later"
        )

    @app.exception_handler(UrlListUnavailable)
    def url_list_unavailable(request: Request, error: UrlListUnavailable) -> JSONResponse:
        logger.error("Could not list URLs", exc_info=error)
        return error_response(503, "SERVICE_UNAVAILABLE", "Could not list the URLs. Try again later")

    # Raised by the framework, for example for an unknown path or method.
    @app.exception_handler(HTTPException)
    def http_error(request: Request, error: HTTPException) -> JSONResponse:
        code = HTTPStatus(error.status_code).name
        return error_response(error.status_code, code, str(error.detail), error.headers)

    @app.exception_handler(Exception)
    def unexpected_error(request: Request, error: Exception) -> JSONResponse:
        logger.error("Unexpected error", exc_info=error)
        return error_response(500, "INTERNAL_ERROR", "Unexpected error")
