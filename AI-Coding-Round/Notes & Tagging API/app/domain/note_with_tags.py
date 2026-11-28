from dataclasses import dataclass

from app.domain.note import Note


@dataclass(frozen=True)
class NoteWithTags:
    note: Note
    tags: list[str]
