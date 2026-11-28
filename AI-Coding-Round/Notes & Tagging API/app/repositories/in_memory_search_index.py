import threading

from app.domain.note_order import SortKey, select_page
from app.domain.note_with_tags import NoteWithTags
from app.repositories.interfaces import SearchIndex


class InMemorySearchIndex(SearchIndex):
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._documents: dict[str, NoteWithTags] = {}

    def save(self, document: NoteWithTags) -> None:
        note_id = document.note.external_id
        with self._lock:
            existing = self._documents.get(note_id)
            if existing is not None and existing.note.version > document.note.version:
                return

            self._documents[note_id] = document

    def search(
        self, *, tags: list[str], start_at: SortKey | None, limit: int
    ) -> list[NoteWithTags]:
        with self._lock:
            matching = [
                document.note
                for document in self._documents.values()
                if set(document.tags).issuperset(tags)
            ]
            page = select_page(matching, start_at, limit)
            return [self._documents[note.external_id] for note in page]
