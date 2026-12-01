from collections.abc import Iterator

import psycopg
import pytest
from psycopg.conninfo import make_conninfo
from psycopg_pool import ConnectionPool

from app.config import Settings, load_settings
from app.jobs.apply_schema import apply_schema

TEST_DATABASE = "key_service_test"


@pytest.fixture
def settings() -> Settings:
    return load_settings()


@pytest.fixture(scope="session")
def test_database_dsn() -> str:
    """Create the test database if it is missing, and apply the schema to it."""
    dsn = load_settings().postgres_dsn
    # CREATE DATABASE cannot run inside a transaction.
    with psycopg.connect(dsn, autocommit=True) as connection:
        exists = connection.execute(
            "SELECT 1 FROM pg_database WHERE datname = %s", (TEST_DATABASE,)
        ).fetchone()
        if not exists:
            connection.execute(f"CREATE DATABASE {TEST_DATABASE}")

    test_dsn = make_conninfo(dsn, dbname=TEST_DATABASE)
    apply_schema(test_dsn)
    return test_dsn


@pytest.fixture
def key_pool(test_database_dsn: str) -> Iterator[ConnectionPool]:
    """A pool on the test database, with an empty keys table."""
    # Large enough for the concurrency test to hold several transactions at once.
    with ConnectionPool(test_database_dsn, min_size=10) as pool:
        pool.wait()
        with pool.connection() as connection:
            connection.execute("TRUNCATE keys")
        yield pool
