import threading
from contextlib import AbstractContextManager

from app.domain.note import Note
from app.domain.note_tag import NoteTag
from app.domain.tag import Tag
from app.repositories.interfaces import NoteRepository


class InMemoryNoteRepository(NoteRepository):
    def __init__(self) -> None:
        # Reentrant, so a locked operation can call other locked operations.
        self._lock = threading.RLock()
        self._notes: dict[str, Note] = {}
        self._note_ids_by_idempotency_key: dict[str, str] = {}
        self._tags: dict[str, Tag] = {}
        self._tag_ids_by_value: dict[str, str] = {}
        # note_id -> tag_id -> link
        self._note_tags: dict[str, dict[str, NoteTag]] = {}

    def transaction(self) -> AbstractContextManager:
        # Holding the lock isolates the block. There is no rollback.
        return self._lock

    def insert_note(self, note: Note) -> Note:
        with self._lock:
            key = note.idempotency_key
            if key is not None:
                existing_note_id = self._note_ids_by_idempotency_key.get(key)
                if existing_note_id is not None:
                    return self._notes[existing_note_id]
                self._note_ids_by_idempotency_key[key] = note.external_id

            self._notes[note.external_id] = note
            return note

    def get_note(self, external_id: str) -> Note | None:
        with self._lock:
            return self._notes.get(external_id)

    def get_or_create_tag(self, tag: Tag) -> Tag:
        with self._lock:
            existing_tag_id = self._tag_ids_by_value.get(tag.value)
            if existing_tag_id is not None:
                return self._tags[existing_tag_id]

            self._tags[tag.external_id] = tag
            self._tag_ids_by_value[tag.value] = tag.external_id
            return tag

    def add_note_tag(self, note_tag: NoteTag) -> None:
        with self._lock:
            if note_tag.note_id not in self._note_tags:
                self._note_tags[note_tag.note_id] = {}
            links = self._note_tags[note_tag.note_id]

            if note_tag.tag_id in links:
                return

            links[note_tag.tag_id] = note_tag

    def get_note_tags(self, note_id: str) -> list[Tag]:
        with self._lock:
            return [self._tags[tag_id] for tag_id in self._note_tags.get(note_id, {})]
