from dataclasses import dataclass
from datetime import datetime, timezone

from app.domain.errors import InvalidInputError
from app.domain.note import Note
from app.domain.note_tag import NoteTag
from app.domain.tag import Tag
from app.domain.validation import (
    validate_id,
    validate_idempotency_key,
    validate_note,
    validate_tags,
)
from app.id_generator import IdGenerator
from app.repositories.interfaces import NoteRepository


@dataclass(frozen=True)
class NoteWithTags:
    note: Note
    tags: list[str]


class NoteService:
    def __init__(self, repository: NoteRepository, id_generator: IdGenerator) -> None:
        self._repository = repository
        self._id_generator = id_generator

    def create_note(
        self,
        *,
        customer_id: str,
        author_id: int,
        note: str,
        tags: list[str],
        idempotency_key: str | None,
    ) -> NoteWithTags:
        """Create a note, or return the existing one if the key was already used."""
        customer_id_errors = validate_id("customer_id", customer_id)
        text, note_errors = validate_note(note)
        tag_values, tag_errors = validate_tags(tags)
        key, key_errors = validate_idempotency_key(idempotency_key)
        errors = [*customer_id_errors, *note_errors, *tag_errors, *key_errors]
        if errors:
            raise InvalidInputError(errors)

        with self._repository.transaction():
            now = datetime.now(timezone.utc)
            new_note = Note(
                external_id=self._id_generator.new_id(),
                customer_id=customer_id,
                author_id=author_id,
                note=text,
                idempotency_key=key,
                created_at=now,
                last_modified_at=now,
            )
            stored_note = self._repository.insert_note(new_note)
            if stored_note.external_id == new_note.external_id:
                self._add_tags(stored_note, tag_values)
            return self._with_tags(stored_note)

    def _add_tags(self, note: Note, tag_values: list[str]) -> None:
        for value in tag_values:
            tag = self._repository.get_or_create_tag(
                Tag(
                    external_id=self._id_generator.new_id(),
                    value=value,
                    created_at=note.created_at,
                    last_modified_at=note.created_at,
                )
            )
            self._repository.add_note_tag(
                NoteTag(
                    external_id=self._id_generator.new_id(),
                    note_id=note.external_id,
                    tag_id=tag.external_id,
                    customer_id=note.customer_id,
                    created_at=note.created_at,
                    last_modified_at=note.created_at,
                )
            )

    def _with_tags(self, note: Note) -> NoteWithTags:
        tags = self._repository.get_note_tags(note.external_id)
        return NoteWithTags(note=note, tags=[tag.value for tag in tags])
