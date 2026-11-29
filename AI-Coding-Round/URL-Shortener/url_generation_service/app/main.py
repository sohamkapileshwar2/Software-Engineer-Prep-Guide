from collections.abc import AsyncIterator, Callable, Sequence
from contextlib import asynccontextmanager

from cassandra.cluster import Session
from fastapi import FastAPI

from app.api import health
from app.config import ApiSettings, load_api_settings
from app.repositories.cassandra_session import close_session, open_session


def create_app(
    settings: ApiSettings | None = None,
    connect: Callable[[Sequence[str]], Session] = open_session,
) -> FastAPI:
    settings = settings or load_api_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        session = connect(settings.cassandra_hosts)
        app.state.cassandra_session = session
        try:
            yield
        finally:
            close_session(session)

    app = FastAPI(title="URL Generation Service", lifespan=lifespan)
    app.include_router(health.router)
    return app
