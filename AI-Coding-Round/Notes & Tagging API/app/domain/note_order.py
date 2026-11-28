"""The order of search results: newest first, then the larger ID first."""

from collections.abc import Iterable
from datetime import datetime

from app.domain.note import Note

SortKey = tuple[datetime, int]


def sort_key(note: Note) -> SortKey:
    # IDs are strings, so compare their numeric value: "11" comes after "9".
    return note.created_at, int(note.external_id)


def select_page(notes: Iterable[Note], start_at: SortKey | None, limit: int) -> list[Note]:
    """Return up to `limit` notes in search order, starting at `start_at` (inclusive)."""
    if start_at is not None:
        notes = [note for note in notes if sort_key(note) <= start_at]
    return sorted(notes, key=sort_key, reverse=True)[:limit]
