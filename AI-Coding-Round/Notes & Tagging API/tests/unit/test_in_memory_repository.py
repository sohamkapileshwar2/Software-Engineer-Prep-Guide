from datetime import datetime, timezone

import pytest

from app.domain.note_tag import NoteTag
from app.domain.tag import Tag
from app.repositories.in_memory_note_repository import InMemoryNoteRepository
from tests.fakes import SequentialIdGenerator

NOW = datetime(2026, 1, 15, 10, 30, tzinfo=timezone.utc)


@pytest.fixture
def repository() -> InMemoryNoteRepository:
    return InMemoryNoteRepository()


@pytest.fixture
def ids() -> SequentialIdGenerator:
    return SequentialIdGenerator()


def make_tag(ids: SequentialIdGenerator, value: str) -> Tag:
    return Tag(external_id=ids.new_id(), value=value, created_at=NOW, last_modified_at=NOW)


def make_note_tag(ids: SequentialIdGenerator, note_id: str, tag_id: str) -> NoteTag:
    return NoteTag(
        external_id=ids.new_id(),
        note_id=note_id,
        tag_id=tag_id,
        customer_id="100",
        created_at=NOW,
        last_modified_at=NOW,
    )


def test_tag_value_used_by_two_notes_is_stored_once(
    repository: InMemoryNoteRepository, ids: SequentialIdGenerator
) -> None:
    """T2.3"""
    first = repository.get_or_create_tag(make_tag(ids, "vip"))
    second = repository.get_or_create_tag(make_tag(ids, "vip"))
    repository.add_note_tag(make_note_tag(ids, "note-1", first.external_id))
    repository.add_note_tag(make_note_tag(ids, "note-2", second.external_id))

    assert second == first
    assert repository.get_note_tags("note-1") == [first]
    assert repository.get_note_tags("note-2") == [first]


def test_note_cannot_hold_the_same_tag_twice(
    repository: InMemoryNoteRepository, ids: SequentialIdGenerator
) -> None:
    """T2.4"""
    tag = repository.get_or_create_tag(make_tag(ids, "vip"))

    repository.add_note_tag(make_note_tag(ids, "note-1", tag.external_id))
    repository.add_note_tag(make_note_tag(ids, "note-1", tag.external_id))

    assert repository.get_note_tags("note-1") == [tag]
