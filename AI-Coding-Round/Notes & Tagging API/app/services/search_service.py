from dataclasses import dataclass

from app.domain.errors import FieldError, InvalidInputError
from app.domain.note_order import SortKey, sort_key
from app.domain.note_with_tags import NoteWithTags
from app.domain.validation import validate_id, validate_limit, validate_search_tags
from app.repositories.interfaces import NoteRepository, SearchIndex
from app.services.note_service import attach_tags


@dataclass(frozen=True)
class SearchPage:
    results: list[NoteWithTags]
    next_cursor: str | None  # None on the last page


class SearchService:
    def __init__(self, repository: NoteRepository, search_index: SearchIndex) -> None:
        self._repository = repository
        self._search_index = search_index

    def search(
        self,
        *,
        customer_id: str | None,
        tags: list[str],
        limit: str | None,
        cursor: str | None,
    ) -> SearchPage:
        """Search one customer's notes, or all notes if no customer is given."""
        customer_id_errors = (
            [] if customer_id is None else validate_id("customer_id", customer_id)
        )
        tag_values, tag_errors = validate_search_tags(tags)
        page_size, limit_errors = validate_limit(limit)
        cursor_errors = [] if cursor is None else validate_id("cursor", cursor)
        errors = [*customer_id_errors, *tag_errors, *limit_errors, *cursor_errors]
        if errors:
            raise InvalidInputError(errors)

        start_at = None if cursor is None else self._position_of(cursor)
        # One extra result shows whether there is a next page.
        if customer_id is None:
            results = self._search_index.search(
                tags=tag_values, start_at=start_at, limit=page_size + 1
            )
        else:
            results = self._search_customer(customer_id, tag_values, start_at, page_size + 1)
        return _to_page(results, page_size)

    def _position_of(self, cursor: str) -> SortKey:
        note = self._repository.get_note(cursor)
        if note is None:
            raise InvalidInputError([FieldError("cursor", "No note has this ID")])
        return sort_key(note)

    def _search_customer(
        self, customer_id: str, tags: list[str], start_at: SortKey | None, limit: int
    ) -> list[NoteWithTags]:
        # One transaction, so that notes and their tags are consistent.
        with self._repository.transaction():
            notes = self._repository.search_customer_notes(
                customer_id=customer_id, tags=tags, start_at=start_at, limit=limit
            )
            return [attach_tags(self._repository, note) for note in notes]


def _to_page(results: list[NoteWithTags], page_size: int) -> SearchPage:
    if len(results) <= page_size:
        return SearchPage(results=results, next_cursor=None)

    first_of_next_page = results[page_size]
    return SearchPage(
        results=results[:page_size],
        next_cursor=first_of_next_page.note.external_id,
    )
