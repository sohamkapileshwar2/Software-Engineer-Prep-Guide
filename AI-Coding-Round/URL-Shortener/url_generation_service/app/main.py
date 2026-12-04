from collections.abc import AsyncIterator, Callable, Sequence
from contextlib import asynccontextmanager
from urllib.parse import urlsplit

import httpx2
import redis
from cassandra.cluster import Session
from confluent_kafka import Producer
from fastapi import FastAPI

from app.api import health, redirect, ui, urls
from app.api.errors import register_error_handlers
from app.clients.cache import RedisUrlCache, UrlCache
from app.clients.event_publisher import EventPublisher, KafkaEventPublisher
from app.clients.key_client import HttpKeyClient, KeyClient
from app.config import ApiSettings, load_api_settings
from app.id_generator import SnowflakeIdGenerator
from app.repositories.cassandra_session import close_session, open_session
from app.repositories.cassandra_url_repository import CassandraUrlRepository
from app.services.redirect_service import RedirectService
from app.services.url_service import UrlService


def create_app(
    settings: ApiSettings | None = None,
    connect: Callable[[Sequence[str]], Session] = open_session,
    key_client: KeyClient | None = None,
    cache: UrlCache | None = None,
    publisher: EventPublisher | None = None,
) -> FastAPI:
    settings = settings or load_api_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        session = connect(settings.cassandra_hosts)
        # Connects on first use, so a Redis outage never blocks startup.
        redis_client = redis.Redis.from_url(
            settings.redis_url,
            socket_connect_timeout=settings.redis_timeout_seconds,
            socket_timeout=settings.redis_timeout_seconds,
        )
        kafka_publisher = None
        if publisher is None:
            # Connects in the background, so a Kafka outage never blocks startup.
            kafka_publisher = KafkaEventPublisher(
                Producer(
                    {
                        "bootstrap.servers": settings.kafka_bootstrap_servers,
                        "queue.buffering.max.messages": settings.publisher_buffer_messages,
                        "message.timeout.ms": 10_000,
                    }
                ),
                settings.click_topic,
            )
        try:
            # Fails at startup if the schema has not been applied.
            session.set_keyspace(settings.cassandra_keyspace)
            with httpx2.Client(
                base_url=settings.key_service_url,
                timeout=settings.key_service_timeout_seconds,
            ) as http:
                app.state.cassandra_session = session
                repository = CassandraUrlRepository(session)
                app.state.redirect_service = RedirectService(
                    repository=repository,
                    cache=cache or RedisUrlCache(redis_client, settings.cache_ttl_seconds),
                    publisher=publisher or kafka_publisher,
                    max_concurrent_lookups=settings.max_concurrent_db_lookups,
                )
                app.state.url_service = UrlService(
                    repository=repository,
                    key_client=key_client or HttpKeyClient(http),
                    id_generator=SnowflakeIdGenerator(settings.snowflake_node_id),
                    own_host=urlsplit(settings.base_url).hostname,
                )
                yield
        finally:
            if kafka_publisher:
                kafka_publisher.close()
            redis_client.close()
            close_session(session)

    app = FastAPI(title="URL Generation Service", lifespan=lifespan)
    app.state.base_url = settings.base_url
    app.include_router(health.router)
    app.include_router(urls.router)
    app.include_router(ui.router)
    # Last, so fixed paths such as /api/health are matched first.
    app.include_router(redirect.router)
    register_error_handlers(app)
    return app
