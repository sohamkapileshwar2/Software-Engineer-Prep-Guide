from abc import ABC, abstractmethod

from app.domain.note import Note
from app.domain.note_tag import NoteTag
from app.domain.tag import Tag


class NoteRepository(ABC):
    @abstractmethod
    def save_note(self, note: Note) -> None: ...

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
