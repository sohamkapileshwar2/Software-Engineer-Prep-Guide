from fastapi import FastAPI, Request, Response
from fastapi.exception_handlers import http_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from app.domain.errors import (
    AppError,
    FieldError,
    InvalidInputError,
    NotFoundError,
    VersionConflictError,
)


class PayloadTooLargeError(AppError):
    code = "PAYLOAD_TOO_LARGE"
    message = "Request body is too large"


class UnsupportedMediaTypeError(AppError):
    code = "UNSUPPORTED_MEDIA_TYPE"
    message = "Request body must be application/json"


_STATUS_BY_ERROR: dict[type[AppError], int] = {
    InvalidInputError: 400,
    NotFoundError: 404,
    VersionConflictError: 409,
    PayloadTooLargeError: 413,
    UnsupportedMediaTypeError: 415,
}


def register_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(AppError, _handle_app_error)
    app.add_exception_handler(RequestValidationError, _handle_request_validation_error)
    app.add_exception_handler(HTTPException, _handle_http_error)
    app.add_exception_handler(Exception, _handle_unexpected_error)


def _error_response(
    status: int, code: str, message: str, details: list[FieldError]
) -> JSONResponse:
    error = {
        "code": code,
        "message": message,
        "details": [{"field": item.field, "message": item.message} for item in details],
    }
    return JSONResponse(status_code=status, content={"error": error})


def _handle_app_error(_: Request, error: AppError) -> JSONResponse:
    status = _STATUS_BY_ERROR[type(error)]
    return _error_response(status, error.code, error.message, error.details)


def _handle_request_validation_error(
    request: Request, error: RequestValidationError
) -> JSONResponse:
    details = []
    for item in error.errors():
        # loc looks like ("body", "tags", 0). Errors about the body as a whole,
        # including malformed JSON, are not tied to a field.
        if item["type"] == "json_invalid" or len(item["loc"]) < 2:
            continue
        details.append(FieldError(_field_name(item["loc"][1:]), item["msg"]))
    return _handle_app_error(request, InvalidInputError(details))


async def _handle_http_error(request: Request, error: HTTPException) -> Response:
    # FastAPI raises a plain 400 when the body cannot be decoded at all.
    if error.status_code == 400:
        return _handle_app_error(request, InvalidInputError())
    return await http_exception_handler(request, error)


def _handle_unexpected_error(_: Request, __: Exception) -> JSONResponse:
    return _error_response(500, "INTERNAL_ERROR", "An unexpected error occurred", [])


def _field_name(path: tuple[str | int, ...]) -> str:
    """Turn ("tags", 0) into "tags[0]"."""
    name = ""
    for part in path:
        if isinstance(part, int):
            name += f"[{part}]"
        else:
            name += f".{part}" if name else part
    return name
