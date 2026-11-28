from fastapi import FastAPI

from app.api import health, notes
from app.api.errors import register_error_handlers
from app.id_generator import IdGenerator, SnowflakeIdGenerator
from app.repositories.in_memory_note_repository import InMemoryNoteRepository
from app.repositories.interfaces import NoteRepository
from app.services.note_service import NoteService

SNOWFLAKE_WORKER_ID = 0


def create_app(
    repository: NoteRepository | None = None,
    id_generator: IdGenerator | None = None,
) -> FastAPI:
    repository = repository or InMemoryNoteRepository()
    id_generator = id_generator or SnowflakeIdGenerator(SNOWFLAKE_WORKER_ID)

    app = FastAPI(title="Notes & Tagging API")
    app.state.note_service = NoteService(repository, id_generator)
    register_error_handlers(app)
    app.include_router(health.router)
    app.include_router(notes.router)
    return app
