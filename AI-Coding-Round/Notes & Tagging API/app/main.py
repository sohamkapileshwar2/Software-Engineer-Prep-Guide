from fastapi import FastAPI

from app.api import health, notes, search
from app.api.errors import register_error_handlers
from app.id_generator import IdGenerator, SnowflakeIdGenerator
from app.repositories.in_memory_note_repository import InMemoryNoteRepository
from app.repositories.in_memory_search_index import InMemorySearchIndex
from app.repositories.interfaces import NoteRepository, SearchIndex
from app.services.note_service import NoteService
from app.services.search_service import SearchService

SNOWFLAKE_WORKER_ID = 0


def create_app(
    repository: NoteRepository | None = None,
    id_generator: IdGenerator | None = None,
    search_index: SearchIndex | None = None,
) -> FastAPI:
    repository = repository or InMemoryNoteRepository()
    id_generator = id_generator or SnowflakeIdGenerator(SNOWFLAKE_WORKER_ID)
    search_index = search_index or InMemorySearchIndex()

    app = FastAPI(title="Notes & Tagging API")
    app.state.note_service = NoteService(repository, id_generator, search_index)
    app.state.search_service = SearchService(repository, search_index)
    register_error_handlers(app)
    app.include_router(health.router)
    app.include_router(notes.router)
    app.include_router(search.router)
    return app
