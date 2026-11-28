from abc import ABC, abstractmethod
from contextlib import AbstractContextManager

from app.domain.note import Note
from app.domain.note_tag import NoteTag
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
    def get_or_create_tag(self, tag: Tag) -> Tag:
        """Return the stored tag with this value, storing the given one if none exists."""

    @abstractmethod
    def add_note_tag(self, note_tag: NoteTag) -> None:
        """Link a tag to a note. Does nothing if the note already has that tag."""

    @abstractmethod
    def get_note_tags(self, note_id: str) -> list[Tag]: ...
