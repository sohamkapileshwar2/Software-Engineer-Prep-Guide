from collections.abc import AsyncIterator, Callable, Sequence
from contextlib import asynccontextmanager
from urllib.parse import urlsplit

import httpx2
from cassandra.cluster import Session
from fastapi import FastAPI

from app.api import health, urls
from app.api.errors import register_error_handlers
from app.clients.key_client import HttpKeyClient, KeyClient
from app.config import ApiSettings, load_api_settings
from app.id_generator import SnowflakeIdGenerator
from app.repositories.cassandra_session import close_session, open_session
from app.repositories.cassandra_url_repository import CassandraUrlRepository
from app.services.url_service import UrlService


def create_app(
    settings: ApiSettings | None = None,
    connect: Callable[[Sequence[str]], Session] = open_session,
    key_client: KeyClient | None = None,
) -> FastAPI:
    settings = settings or load_api_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        session = connect(settings.cassandra_hosts)
        try:
            # Fails at startup if the schema has not been applied.
            session.set_keyspace(settings.cassandra_keyspace)
            with httpx2.Client(
                base_url=settings.key_service_url,
                timeout=settings.key_service_timeout_seconds,
            ) as http:
                app.state.cassandra_session = session
                app.state.url_service = UrlService(
                    repository=CassandraUrlRepository(session),
                    key_client=key_client or HttpKeyClient(http),
                    id_generator=SnowflakeIdGenerator(settings.snowflake_node_id),
                    own_host=urlsplit(settings.base_url).hostname,
                )
                yield
        finally:
            close_session(session)

    app = FastAPI(title="URL Generation Service", lifespan=lifespan)
    app.state.base_url = settings.base_url
    app.include_router(health.router)
    app.include_router(urls.router)
    register_error_handlers(app)
    return app
