import itertools
import uuid

from app.repositories.interfaces import NoteRepository


class SequentialIdGenerator:
    """Predictable IDs for tests: "1", "2", "3", ..."""

    def __init__(self) -> None:
        self._ids = itertools.count(1)

    def new_id(self) -> str:
        return str(next(self._ids))


def new_key_headers() -> dict[str, str]:
    """Headers for a create request with an unused idempotency key."""
    return {"Idempotency-Key": str(uuid.uuid4())}


def count_stored_notes(repository: NoteRepository) -> int:
    """Count notes created with SequentialIdGenerator IDs."""
    return sum(repository.get_note(str(number)) is not None for number in range(1, 1000))
