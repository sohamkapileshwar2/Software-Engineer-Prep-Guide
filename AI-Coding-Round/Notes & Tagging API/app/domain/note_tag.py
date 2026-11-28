from dataclasses import dataclass

from app.domain.entity import Entity


@dataclass(frozen=True, kw_only=True)
class NoteTag(Entity):
    note_id: str
    tag_id: str
    customer_id: str
