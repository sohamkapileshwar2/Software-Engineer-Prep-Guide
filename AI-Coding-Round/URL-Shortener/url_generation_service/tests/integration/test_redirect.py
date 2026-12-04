import uuid
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from app.domain.url import Url
from app.main import create_app
from app.repositories.cassandra_url_repository import CassandraUrlRepository
from tests.factories import FailingCache, StubCache, StubPublisher, make_url

LONG_URL = "https://excalidraw.com/some/path?x=1"


@pytest.fixture
def repository(cassandra_session) -> CassandraUrlRepository:
    return CassandraUrlRepository(cassandra_session)


@pytest.fixture
def make_client(app_settings):
    clients = []

    def make(cache=None, settings=None) -> TestClient:
        app = create_app(
            settings or app_settings,
            cache=cache if cache is not None else StubCache(),
            publisher=StubPublisher(),
        )
        client = TestClient(app, follow_redirects=False)
        client.__enter__()
        clients.append(client)
        return client

    yield make
    for client in clients:
        client.__exit__(None, None, None)


def store(repository, long_url=LONG_URL) -> Url:
    url = make_url(uuid.uuid4().hex[:7], long_url)
    assert repository.insert_if_absent(url)
    return url


def test_t4_1_a_known_code_returns_302_with_the_long_url(make_client, repository):
    url = store(repository)

    response = make_client().get(f"/{url.short_code}")

    assert response.status_code == 302
    assert response.headers["location"] == LONG_URL


def test_t4_2_an_unknown_code_returns_404_and_is_not_cached(make_client):
    cache = StubCache()

    response = make_client(cache).get("/zzzzzzz")

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "NOT_FOUND"
    assert cache.entries == {}


@pytest.mark.parametrize("path", ["/abc123", "/abc12345", "/abc-123", "/abc123!", "/abc/1234", "/"])
def test_t4_3_other_paths_return_404_in_the_error_shape(make_client, path):
    response = make_client().get(path)

    assert response.status_code == 404
    assert response.json().keys() == {"error"}


def test_t4_4_the_health_path_still_reaches_the_health_handler(make_client):
    assert make_client().get("/api/health").status_code == 200


def test_t4_5_a_miss_fills_the_cache_and_the_next_request_skips_the_database(
    make_client, repository, cassandra_session
):
    url = store(repository)
    client = make_client()
    assert client.get(f"/{url.short_code}").status_code == 302

    cassandra_session.execute("DELETE FROM urls_by_code WHERE short_code = %s", (url.short_code,))

    # Served from the cache, because the row is gone.
    response = client.get(f"/{url.short_code}")
    assert response.status_code == 302
    assert response.headers["location"] == LONG_URL


def test_t4_8_with_the_cache_failing_redirects_come_from_the_database(make_client, repository):
    url = store(repository)

    response = make_client(FailingCache()).get(f"/{url.short_code}")

    assert response.status_code == 302
    assert response.headers["location"] == LONG_URL


def test_t4_10_a_database_failure_on_a_miss_returns_503(make_client, repository, monkeypatch):
    url = store(repository)
    client = make_client()

    def fail(self, short_code):
        raise RuntimeError("down")

    monkeypatch.setattr(CassandraUrlRepository, "find_by_code", fail)
    response = client.get(f"/{url.short_code}")

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "SERVICE_UNAVAILABLE"
    assert "down" not in response.text
