from datetime import datetime, timezone

from app.domain.note import Note
from app.domain.note_tag import NoteTag
from app.domain.note_with_tags import NoteWithTags
from app.domain.tag import Tag
from app.repositories.in_memory_note_repository import InMemoryNoteRepository
from app.repositories.in_memory_search_index import InMemorySearchIndex
from app.services.search_service import SearchService

NOW = datetime(2026, 1, 15, 10, 30, tzinfo=timezone.utc)
TIMES = {"created_at": NOW, "last_modified_at": NOW}


def make_note(note_id: str) -> Note:
    return Note(external_id=note_id, customer_id="100", author_id=45, note="Hello", **TIMES)


def test_each_filter_combination_uses_the_correct_source() -> None:
    """T5.15"""
    # Each source holds a different note, which shows where a result came from.
    repository = InMemoryNoteRepository()
    repository.insert_note(make_note("1"))
    tag = repository.get_or_create_tag(Tag(external_id="10", value="vip", **TIMES))
    repository.add_note_tag(
        NoteTag(external_id="20", note_id="1", tag_id=tag.external_id, customer_id="100", **TIMES)
    )
    search_index = InMemorySearchIndex()
    search_index.save(NoteWithTags(note=make_note("2"), tags=["vip"]))
    service = SearchService(repository, search_index)

    cases = [
        ("100", ["vip"], "1"),
        ("100", [], "1"),
        (None, ["vip"], "2"),
        (None, [], "2"),
    ]

    for customer_id, tags, expected_id in cases:
        page = service.search(customer_id=customer_id, tags=tags, limit=None, cursor=None)

        found = [result.note.external_id for result in page.results]
        assert found == [expected_id], (customer_id, tags)
