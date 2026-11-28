from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.errors import PayloadTooLargeError, UnsupportedMediaTypeError
from app.domain.errors import (
    FieldError,
    InvalidInputError,
    NotFoundError,
    VersionConflictError,
)
from app.main import create_app


def app_that_raises(error: Exception) -> FastAPI:
    app = create_app()

    @app.get("/raise")
    def raise_error() -> None:
        raise error

    return app


def test_each_error_returns_its_status_code_and_envelope() -> None:
    """T3.15"""
    cases = [
        (
            InvalidInputError([FieldError("tags[0]", "Tag must not be empty")]),
            400,
            "VALIDATION_ERROR",
            [{"field": "tags[0]", "message": "Tag must not be empty"}],
        ),
        (NotFoundError(), 404, "NOT_FOUND", []),
        (VersionConflictError(), 409, "VERSION_CONFLICT", []),
        (PayloadTooLargeError(), 413, "PAYLOAD_TOO_LARGE", []),
        (UnsupportedMediaTypeError(), 415, "UNSUPPORTED_MEDIA_TYPE", []),
    ]

    for error, status, code, details in cases:
        response = TestClient(app_that_raises(error)).get("/raise")

        assert response.status_code == status
        assert response.json() == {
            "error": {"code": code, "message": error.message, "details": details}
        }


def test_unexpected_error_returns_500_without_leaking_its_message() -> None:
    """T3.16"""
    app = app_that_raises(RuntimeError("secret detail"))

    response = TestClient(app, raise_server_exceptions=False).get("/raise")

    assert response.status_code == 500
    assert response.json()["error"]["code"] == "INTERNAL_ERROR"
    assert "secret detail" not in response.text
