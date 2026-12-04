import os
from collections.abc import Iterator
from dataclasses import replace

import pytest
from cassandra.cluster import Session

from app.config import ApiSettings, load_api_settings, load_cassandra_settings
from app.jobs.apply_schema import apply_schema
from app.repositories.cassandra_session import close_session, open_session

TEST_KEYSPACE = "url_shortener_test"


@pytest.fixture
def api_settings() -> ApiSettings:
    return load_api_settings({"SNOWFLAKE_NODE_ID": "1", **os.environ})


@pytest.fixture
def app_settings(api_settings: ApiSettings, cassandra_session: Session) -> ApiSettings:
    """Settings for running the app against the test keyspace."""
    return replace(api_settings, cassandra_keyspace=TEST_KEYSPACE)


@pytest.fixture(scope="session")
def cassandra_session() -> Iterator[Session]:
    """A session on a freshly created test keyspace."""
    settings = load_cassandra_settings()
    session = open_session(settings.cassandra_hosts)
    try:
        session.execute(f"DROP KEYSPACE IF EXISTS {TEST_KEYSPACE}", timeout=60)
        apply_schema(session, TEST_KEYSPACE, settings.cassandra_replication_factor)
        yield session
    finally:
        close_session(session)
