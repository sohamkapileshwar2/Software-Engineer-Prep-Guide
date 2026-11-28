from abc import ABC, abstractmethod
from contextlib import AbstractContextManager

from app.domain.note import Note
from app.domain.note_order import SortKey
from app.domain.note_tag import NoteTag
from app.domain.note_with_tags import NoteWithTags
from app.domain.tag import Tag


class NoteRepository(ABC):
    @abstractmethod
    def transaction(self) -> AbstractContextManager:
        """Run the calls made inside the block as one atomic operation."""

    @abstractmethod
    def insert_note(self, note: Note) -> Note:
        """Store the note unless another note already has its idempotency key.

        Return the stored note: the given one, or the one that holds the key.
        """

    @abstractmethod
    def get_note(self, external_id: str) -> Note | None: ...

    @abstractmethod
    def update_note(self, note: Note) -> None:
        """Replace the stored note that has the same external ID."""

    @abstractmethod
    def get_or_create_tag(self, tag: Tag) -> Tag:
        """Return the stored tag with this value, storing the given one if none exists."""

    @abstractmethod
    def add_note_tag(self, note_tag: NoteTag) -> None:
        """Link a tag to a note. Does nothing if the note already has that tag."""

    @abstractmethod
    def remove_note_tags(self, note_id: str) -> None:
        """Unlink every tag from a note. The tags themselves are kept."""

    @abstractmethod
    def get_note_tags(self, note_id: str) -> list[Tag]: ...

    @abstractmethod
    def search_customer_notes(
        self, *, customer_id: str, tags: list[str], start_at: SortKey | None, limit: int
    ) -> list[Note]:
        """Return the customer's notes that have all the tags, in search order.

        `start_at` is inclusive. No tags matches every note.
        """


class SearchIndex(ABC):
    """Searches notes across customers. Stands in for Elasticsearch."""

    @abstractmethod
    def save(self, document: NoteWithTags) -> None:
        """Add or replace a note. Ignored if the index holds a newer version of it."""

    @abstractmethod
    def search(
        self, *, tags: list[str], start_at: SortKey | None, limit: int
    ) -> list[NoteWithTags]:
        """Return the notes that have all the tags, in search order.

        `start_at` is inclusive. No tags matches every note.
        """
