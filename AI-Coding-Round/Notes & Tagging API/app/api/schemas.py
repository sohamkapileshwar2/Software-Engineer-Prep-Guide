from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.services.note_service import NoteWithTags


class CreateNoteRequest(BaseModel):
    # strict: no type coercion, so "45" is not accepted as an integer.
    model_config = ConfigDict(strict=True, extra="forbid")

    customer_id: str
    author_id: int
    note: str
    tags: list[str] = Field(default_factory=list)


class NoteResponse(BaseModel):
    note_id: str
    customer_id: str
    author_id: int
    note: str
    tags: list[str]
    version: int
    created_at: datetime
    last_modified_at: datetime

    @classmethod
    def from_note(cls, result: NoteWithTags) -> "NoteResponse":
        note = result.note
        return cls(
            note_id=note.external_id,
            customer_id=note.customer_id,
            author_id=note.author_id,
            note=note.note,
            tags=result.tags,
            version=note.version,
            created_at=note.created_at,
            last_modified_at=note.last_modified_at,
        )
