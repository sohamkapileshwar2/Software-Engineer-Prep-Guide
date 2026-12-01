"""Settings read from environment variables.

The API server and the click worker load separate settings, so the worker does
not need settings that only the API uses.
"""

import math
import os
import re
from collections.abc import Mapping
from dataclasses import dataclass

MAX_SNOWFLAKE_NODE_ID = 1023  # Snowflake IDs reserve 10 bits for the node ID.
DEFAULT_HEARTBEAT_SECONDS = 5.0
# The keyspace name is written into schema statements, so only plain names pass.
KEYSPACE_NAME = re.compile(r"[A-Za-z][A-Za-z0-9_]{0,47}")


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


@dataclass(frozen=True)
class WorkerSettings:
    heartbeat_seconds: float
    num_workers: int


def load_api_settings(env: Mapping[str, str] = os.environ) -> ApiSettings:
    cassandra = load_cassandra_settings(env)
    return ApiSettings(
        base_url=env.get("BASE_URL", "http://localhost:8000"),
        cassandra_hosts=cassandra.cassandra_hosts,
        cassandra_keyspace=cassandra.cassandra_keyspace,
        cassandra_replication_factor=cassandra.cassandra_replication_factor,
        snowflake_node_id=_snowflake_node_id(env),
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
        heartbeat_seconds=_heartbeat_seconds(env),
        num_workers=_num_workers(env),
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


def _heartbeat_seconds(env: Mapping[str, str]) -> float:
    raw = env.get("WORKER_HEARTBEAT_SECONDS", str(DEFAULT_HEARTBEAT_SECONDS))
    try:
        value = float(raw)
    except ValueError:
        value = math.nan
    if not math.isfinite(value) or value <= 0:
        raise ConfigError("WORKER_HEARTBEAT_SECONDS must be a number greater than 0")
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
