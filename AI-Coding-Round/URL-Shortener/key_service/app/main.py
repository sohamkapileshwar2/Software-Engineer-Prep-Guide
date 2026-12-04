from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager

from fastapi import FastAPI
from psycopg_pool import ConnectionPool

from app.api import health, keys
from app.api.errors import register_error_handlers
from app.config import Settings, load_settings
from app.repositories.postgres_key_repository import PostgresKeyRepository
from app.repositories.postgres_pool import open_pool
from app.services.key_buffer import KeyBuffer


def create_app(
    settings: Settings | None = None,
    connect: Callable[[str], ConnectionPool] = open_pool,
) -> FastAPI:
    settings = settings or load_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        pool = connect(settings.postgres_dsn)
        app.state.postgres_pool = pool
        app.state.key_buffer = KeyBuffer(PostgresKeyRepository(pool))
        try:
            yield
        finally:
            pool.close()

    app = FastAPI(title="Key Service", lifespan=lifespan)
    app.include_router(health.router)
    app.include_router(keys.router)
    register_error_handlers(app)
    return app
