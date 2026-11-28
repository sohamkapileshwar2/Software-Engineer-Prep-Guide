from datetime import datetime, timezone

from app.domain.note import Note
from app.domain.note_with_tags import NoteWithTags
from app.repositories.in_memory_note_repository import InMemoryNoteRepository
from app.repositories.in_memory_search_index import InMemorySearchIndex
from app.services.note_service import NoteService
from tests.fakes import SequentialIdGenerator

NOW = datetime(2026, 1, 15, 10, 30, tzinfo=timezone.utc)
KEY = "7f9c2b1e-4a6d-4f0e-9c3a-2d8b5e1a6f42"


def make_document(version: int, tags: list[str]) -> NoteWithTags:
    note = Note(
        external_id="1",
        customer_id="100",
        author_id=45,
        note="Hello",
        version=version,
        created_at=NOW,
        last_modified_at=NOW,
    )
    return NoteWithTags(note=note, tags=tags)


def search_all(search_index: InMemorySearchIndex) -> list[NoteWithTags]:
    return search_index.search(tags=[], start_at=None, limit=10)


def test_a_create_and_a_tag_update_both_reach_the_index() -> None:
    """T5.13"""
    search_index = InMemorySearchIndex()
    service = NoteService(InMemoryNoteRepository(), SequentialIdGenerator(), search_index)

    created = service.create_note(
        customer_id="100", author_id=45, note="Hello", tags=["old"], idempotency_key=KEY
    )
    assert search_all(search_index) == [created]

    updated = service.update_tags(note_id=created.note.external_id, tags=["new"], version=1)
    assert search_all(search_index) == [updated]


def test_saving_an_older_version_does_not_replace_a_newer_one() -> None:
    """T5.14"""
    search_index = InMemorySearchIndex()
    newer = make_document(version=2, tags=["new"])

    search_index.save(newer)
    search_index.save(make_document(version=1, tags=["old"]))

    assert search_all(search_index) == [newer]
