from dataclasses import dataclass


@dataclass(frozen=True)
class FieldError:
    field: str
    message: str


class AppError(Exception):
    """An expected failure that is reported to the client."""

    code: str
    message: str

    def __init__(self, details: list[FieldError] | None = None) -> None:
        super().__init__(self.message)
        self.details = details or []


class InvalidInputError(AppError):
    code = "VALIDATION_ERROR"
    message = "Request validation failed"


class NotFoundError(AppError):
    code = "NOT_FOUND"
    message = "Resource not found"


class VersionConflictError(AppError):
    code = "VERSION_CONFLICT"
    message = "The note was changed by another request"
