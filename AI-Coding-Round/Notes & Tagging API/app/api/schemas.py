from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.domain.note_with_tags import NoteWithTags
from app.services.search_service import SearchPage


class CreateNoteRequest(BaseModel):
    # strict: no type coercion, so "45" is not accepted as an integer.
    model_config = ConfigDict(strict=True, extra="forbid")

    customer_id: str
    author_id: int
    note: str
    tags: list[str] = Field(default_factory=list)


class UpdateTagsRequest(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    tags: list[str]
    version: int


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


class SearchResponse(BaseModel):
    has_more: bool
    next_cursor: str | None
    data: list[NoteResponse]

    @classmethod
    def from_page(cls, page: SearchPage) -> "SearchResponse":
        return cls(
            has_more=page.next_cursor is not None,
            next_cursor=page.next_cursor,
            data=[NoteResponse.from_note(result) for result in page.results],
        )
