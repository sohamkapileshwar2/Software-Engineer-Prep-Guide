"""Settings read from environment variables.

The API server and the click worker load separate settings, so the worker does
not need settings that only the API uses.
"""

import math
import os
import re
from collections.abc import Mapping
from dataclasses import dataclass
from urllib.parse import urlsplit

MAX_SNOWFLAKE_NODE_ID = 1023  # Snowflake IDs reserve 10 bits for the node ID.
DEFAULT_HEARTBEAT_SECONDS = 5.0
DEFAULT_KEY_SERVICE_TIMEOUT_SECONDS = 2.0
DEFAULT_REDIS_TIMEOUT_SECONDS = 0.2
DEFAULT_MAX_CONCURRENT_DB_LOOKUPS = 50
DEFAULT_CACHE_TTL_SECONDS = 300
DEFAULT_KAFKA_BOOTSTRAP_SERVERS = "localhost:9092"
DEFAULT_CLICK_TOPIC = "click-events"
DEFAULT_PUBLISHER_BUFFER_MESSAGES = 100_000
DEFAULT_BATCH_MAX_MESSAGES = 50_000
DEFAULT_BATCH_FLUSH_SECONDS = 5.0
# The keyspace name is written into schema statements, so only plain names pass.
KEYSPACE_NAME = re.compile(r"[A-Za-z][A-Za-z0-9_]{0,47}")


KAFKA_TOPIC_NAME = re.compile(r"[A-Za-z0-9._-]{1,200}")


class ConfigError(ValueError):
    pass


@dataclass(frozen=True)
class CassandraSettings:
    cassandra_hosts: tuple[str, ...]
    cassandra_keyspace: str
    cassandra_replication_factor: int


@dataclass(frozen=True)
class ApiSettings:
    base_url: str
    cassandra_hosts: tuple[str, ...]
    cassandra_keyspace: str
    cassandra_replication_factor: int
    snowflake_node_id: int
    key_service_url: str
    key_service_timeout_seconds: float
    redis_url: str
    redis_timeout_seconds: float
    cache_ttl_seconds: int
    max_concurrent_db_lookups: int
    kafka_bootstrap_servers: str
    click_topic: str
    publisher_buffer_messages: int


@dataclass(frozen=True)
class WorkerSettings:
    heartbeat_seconds: float
    num_workers: int
    kafka_bootstrap_servers: str
    click_topic: str
    consumer_group: str
    batch_max_messages: int
    batch_flush_seconds: float


def load_api_settings(env: Mapping[str, str] = os.environ) -> ApiSettings:
    cassandra = load_cassandra_settings(env)
    return ApiSettings(
        base_url=_http_url(env, "BASE_URL", "http://localhost:8000"),
        cassandra_hosts=cassandra.cassandra_hosts,
        cassandra_keyspace=cassandra.cassandra_keyspace,
        cassandra_replication_factor=cassandra.cassandra_replication_factor,
        snowflake_node_id=_snowflake_node_id(env),
        key_service_url=_http_url(env, "KEY_SERVICE_URL", "http://localhost:8001"),
        key_service_timeout_seconds=_positive_seconds(
            env, "KEY_SERVICE_TIMEOUT_SECONDS", DEFAULT_KEY_SERVICE_TIMEOUT_SECONDS
        ),
        redis_url=_redis_url(env),
        redis_timeout_seconds=_positive_seconds(
            env, "REDIS_TIMEOUT_SECONDS", DEFAULT_REDIS_TIMEOUT_SECONDS
        ),
        cache_ttl_seconds=_cache_ttl_seconds(env),
        max_concurrent_db_lookups=_max_concurrent_db_lookups(env),
        kafka_bootstrap_servers=_kafka_bootstrap_servers(env),
        click_topic=_click_topic(env),
        publisher_buffer_messages=_positive_integer(
            env, "KAFKA_BUFFER_MAX_MESSAGES", DEFAULT_PUBLISHER_BUFFER_MESSAGES
        ),
    )


def load_cassandra_settings(env: Mapping[str, str] = os.environ) -> CassandraSettings:
    hosts = env.get("CASSANDRA_HOSTS", "127.0.0.1").split(",")
    return CassandraSettings(
        cassandra_hosts=tuple(host.strip() for host in hosts if host.strip()),
        cassandra_keyspace=_keyspace(env),
        cassandra_replication_factor=_replication_factor(env),
    )


def load_worker_settings(env: Mapping[str, str] = os.environ) -> WorkerSettings:
    return WorkerSettings(
        heartbeat_seconds=_positive_seconds(
            env, "WORKER_HEARTBEAT_SECONDS", DEFAULT_HEARTBEAT_SECONDS
        ),
        num_workers=_num_workers(env),
        kafka_bootstrap_servers=_kafka_bootstrap_servers(env),
        click_topic=_click_topic(env),
        consumer_group=env.get("CLICK_CONSUMER_GROUP", "click-workers").strip() or "click-workers",
        batch_max_messages=_positive_integer(
            env, "BATCH_MAX_MESSAGES", DEFAULT_BATCH_MAX_MESSAGES
        ),
        batch_flush_seconds=_positive_seconds(
            env, "BATCH_FLUSH_SECONDS", DEFAULT_BATCH_FLUSH_SECONDS
        ),
    )


def _keyspace(env: Mapping[str, str]) -> str:
    value = env.get("CASSANDRA_KEYSPACE", "url_shortener")
    if not KEYSPACE_NAME.fullmatch(value):
        raise ConfigError(
            "CASSANDRA_KEYSPACE must start with a letter and have up to 48 letters, digits or underscores"
        )
    return value


def _replication_factor(env: Mapping[str, str]) -> int:
    value = _integer(env.get("CASSANDRA_REPLICATION_FACTOR", "2"))
    if value is None or value < 1:
        raise ConfigError("CASSANDRA_REPLICATION_FACTOR must be a positive integer")
    return value


def _snowflake_node_id(env: Mapping[str, str]) -> int:
    value = _integer(env.get("SNOWFLAKE_NODE_ID", ""))
    if value is None or not 0 <= value <= MAX_SNOWFLAKE_NODE_ID:
        raise ConfigError(
            f"SNOWFLAKE_NODE_ID is required and must be an integer from 0 to {MAX_SNOWFLAKE_NODE_ID}"
        )
    return value


def _positive_seconds(env: Mapping[str, str], name: str, default: float) -> float:
    try:
        value = float(env.get(name, str(default)))
    except ValueError:
        value = math.nan
    if not math.isfinite(value) or value <= 0:
        raise ConfigError(f"{name} must be a number greater than 0")
    return value


def _http_url(env: Mapping[str, str], name: str, default: str) -> str:
    value = env.get(name, default).rstrip("/")
    try:
        parts = urlsplit(value)
        parts.port  # Raises for an invalid port.
        valid = parts.scheme in ("http", "https") and bool(parts.hostname)
    except ValueError:
        valid = False
    if not valid:
        raise ConfigError(f"{name} must be an http or https URL with a host")
    return value


def _redis_url(env: Mapping[str, str]) -> str:
    value = env.get("REDIS_URL", "redis://localhost:6379/0")
    try:
        parts = urlsplit(value)
        parts.port  # Raises for an invalid port.
        valid = parts.scheme in ("redis", "rediss") and bool(parts.hostname)
    except ValueError:
        valid = False
    if not valid:
        raise ConfigError("REDIS_URL must be a redis or rediss URL with a host")
    return value


def _cache_ttl_seconds(env: Mapping[str, str]) -> int:
    value = _integer(env.get("REDIS_CACHE_TTL_SECONDS", str(DEFAULT_CACHE_TTL_SECONDS)))
    if value is None or value < 1:
        raise ConfigError("REDIS_CACHE_TTL_SECONDS must be a positive integer")
    return value


def _max_concurrent_db_lookups(env: Mapping[str, str]) -> int:
    value = _integer(env.get("MAX_CONCURRENT_DB_LOOKUPS", str(DEFAULT_MAX_CONCURRENT_DB_LOOKUPS)))
    if value is None or value < 1:
        raise ConfigError("MAX_CONCURRENT_DB_LOOKUPS must be a positive integer")
    return value


def _kafka_bootstrap_servers(env: Mapping[str, str]) -> str:
    value = env.get("KAFKA_BOOTSTRAP_SERVERS", DEFAULT_KAFKA_BOOTSTRAP_SERVERS).strip()
    if not value:
        raise ConfigError("KAFKA_BOOTSTRAP_SERVERS must not be empty")
    return value


def _click_topic(env: Mapping[str, str]) -> str:
    value = env.get("CLICK_TOPIC", DEFAULT_CLICK_TOPIC)
    if not KAFKA_TOPIC_NAME.fullmatch(value):
        raise ConfigError("CLICK_TOPIC must be 1 to 200 letters, digits, dots, dashes or underscores")
    return value


def _positive_integer(env: Mapping[str, str], name: str, default: int) -> int:
    value = _integer(env.get(name, str(default)))
    if value is None or value < 1:
        raise ConfigError(f"{name} must be a positive integer")
    return value


def _num_workers(env: Mapping[str, str]) -> int:
    value = _integer(env.get("NUM_WORKERS", "2"))
    if value is None or value < 1:
        raise ConfigError("NUM_WORKERS must be a positive integer")
    return value


def _integer(raw: str) -> int | None:
    try:
        return int(raw)
    except ValueError:
        return None
