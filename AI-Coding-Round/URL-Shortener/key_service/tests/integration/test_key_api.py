import re
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.repositories.postgres_key_repository import PostgresKeyRepository
from app.services.key_buffer import KeyBuffer
from tests.factories import make_keys

NO_KEY_ERROR = {"error": {"code": "NO_KEY_AVAILABLE", "message": "No key is available"}}


@pytest.fixture
def repository(key_pool) -> PostgresKeyRepository:
    return PostgresKeyRepository(key_pool)


@pytest.fixture
def app(key_pool, test_database_dsn):
    # `key_pool` empties the table before the app starts.
    return create_app(Settings(postgres_dsn=test_database_dsn))


def test_t3_1_two_instances_never_hand_out_the_same_key(repository):
    keys = make_keys(300)
    repository.add_keys(keys)
    buffers = [KeyBuffer(repository, batch_size=20, low_watermark=5) for _ in range(2)]

    with ThreadPoolExecutor(max_workers=10) as executor:
        handed_out = list(
            executor.map(lambda n: buffers[n % 2].next_key(), range(200))
        )

    assert len(set(handed_out)) == 200
    assert set(handed_out) <= set(keys)


def test_t3_5_post_key_returns_200_with_a_key(app, repository):
    repository.add_keys(["abc1234"])

    with TestClient(app) as client:
        response = client.post("/key")

    assert response.status_code == 200
    assert response.json() == {"uniqueKey": "abc1234"}
    assert re.fullmatch(r"[0-9A-Za-z]{7}", response.json()["uniqueKey"])


def test_t3_4_an_empty_pool_returns_503_in_the_error_shape(app):
    with TestClient(app) as client:
        response = client.post("/key")

    assert response.status_code == 503
    assert response.json() == NO_KEY_ERROR


def test_t3_17_with_the_database_unavailable_held_keys_are_served_then_503(app, repository):
    repository.add_keys(make_keys(2))

    with TestClient(app) as client:
        first = client.post("/key")
        app.state.postgres_pool.close()
        second = client.post("/key")
        third = client.post("/key")

    assert [first.status_code, second.status_code] == [200, 200]
    assert first.json() != second.json()
    assert third.status_code == 503
    assert third.json() == NO_KEY_ERROR


@pytest.mark.parametrize(
    ("method", "path", "status", "code"),
    [("get", "/key", 405, "METHOD_NOT_ALLOWED"), ("get", "/missing", 404, "NOT_FOUND")],
)
def test_t3_22_other_errors_use_the_error_shape(app, method, path, status, code):
    with TestClient(app) as client:
        response = client.request(method, path)

    assert response.status_code == status
    assert response.json()["error"]["code"] == code


def test_t3_22_an_unexpected_error_returns_500_without_its_message(app):
    class BrokenBuffer:
        def next_key(self) -> str:
            raise RuntimeError("secret detail")

    with TestClient(app, raise_server_exceptions=False) as client:
        app.state.key_buffer = BrokenBuffer()
        response = client.post("/key")

    assert response.status_code == 500
    assert response.json() == {
        "error": {"code": "INTERNAL_ERROR", "message": "Unexpected error"}
    }
