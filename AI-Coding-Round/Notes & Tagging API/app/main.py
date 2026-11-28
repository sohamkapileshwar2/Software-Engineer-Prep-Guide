from fastapi import FastAPI

from app.api import health
from app.id_generator import IdGenerator, SnowflakeIdGenerator
from app.repositories.in_memory_note_repository import InMemoryNoteRepository
from app.repositories.interfaces import NoteRepository

SNOWFLAKE_WORKER_ID = 0


def create_app(
    repository: NoteRepository | None = None,
    id_generator: IdGenerator | None = None,
) -> FastAPI:
    app = FastAPI(title="Notes & Tagging API")
    app.state.repository = repository or InMemoryNoteRepository()
    app.state.id_generator = id_generator or SnowflakeIdGenerator(SNOWFLAKE_WORKER_ID)
    app.include_router(health.router)
    return app
