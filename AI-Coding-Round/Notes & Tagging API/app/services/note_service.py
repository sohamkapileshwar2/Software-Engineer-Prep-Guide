from dataclasses import replace
from datetime import datetime, timezone

from app.domain.errors import InvalidInputError, NotFoundError, VersionConflictError
from app.domain.note import Note
from app.domain.note_tag import NoteTag
from app.domain.note_with_tags import NoteWithTags
from app.domain.tag import Tag
from app.domain.validation import (
    validate_id,
    validate_idempotency_key,
    validate_note,
    validate_tags,
)
from app.id_generator import IdGenerator
from app.repositories.interfaces import NoteRepository, SearchIndex


def attach_tags(repository: NoteRepository, note: Note) -> NoteWithTags:
    tags = repository.get_note_tags(note.external_id)
    return NoteWithTags(note=note, tags=[tag.value for tag in tags])


class NoteService:
    def __init__(
        self,
        repository: NoteRepository,
        id_generator: IdGenerator,
        search_index: SearchIndex,
    ) -> None:
        self._repository = repository
        self._id_generator = id_generator
        self._search_index = search_index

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
            result = attach_tags(self._repository, stored_note)

        # Saved after the write has succeeded, so the index never holds more than the repository.
        self._search_index.save(result)
        return result

    def get_note(self, note_id: str) -> NoteWithTags:
        errors = validate_id("note_id", note_id)
        if errors:
            raise InvalidInputError(errors)

        with self._repository.transaction():
            return attach_tags(self._repository, self._find_note(note_id))

    def update_tags(self, *, note_id: str, tags: list[str], version: int) -> NoteWithTags:
        """Replace all tags of a note, if the caller has seen its current version."""
        note_id_errors = validate_id("note_id", note_id)
        tag_values, tag_errors = validate_tags(tags)
        errors = [*note_id_errors, *tag_errors]
        if errors:
            raise InvalidInputError(errors)

        # The version check and the write must not be separated.
        with self._repository.transaction():
            current_note = self._find_note(note_id)
            if current_note.version != version:
                raise VersionConflictError

            updated_note = replace(
                current_note,
                version=current_note.version + 1,
                last_modified_at=datetime.now(timezone.utc),
            )
            self._repository.update_note(updated_note)
            self._repository.remove_note_tags(note_id)
            self._add_tags(updated_note, tag_values)
            result = attach_tags(self._repository, updated_note)

        self._search_index.save(result)
        return result

    def _find_note(self, note_id: str) -> Note:
        note = self._repository.get_note(note_id)
        if note is None:
            raise NotFoundError
        return note

    def _add_tags(self, note: Note, tag_values: list[str]) -> None:
        for value in tag_values:
            tag = self._repository.get_or_create_tag(
                Tag(
                    external_id=self._id_generator.new_id(),
                    value=value,
                    created_at=note.last_modified_at,
                    last_modified_at=note.last_modified_at,
                )
            )
            self._repository.add_note_tag(
                NoteTag(
                    external_id=self._id_generator.new_id(),
                    note_id=note.external_id,
                    tag_id=tag.external_id,
                    customer_id=note.customer_id,
                    created_at=note.last_modified_at,
                    last_modified_at=note.last_modified_at,
                )
            )
