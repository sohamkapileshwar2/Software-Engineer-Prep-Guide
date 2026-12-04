import uuid
from datetime import datetime

import pytest
from fastapi.testclient import TestClient

from app.errors import KeyServiceError
from app.main import create_app
from app.repositories.cassandra_url_repository import CassandraUrlRepository
from tests.factories import StubKeyClient

LONG_URL = "https://excalidraw.com"


def new_code() -> str:
    # A new code per test, so tests do not see each other's rows.
    return uuid.uuid4().hex[:7]


@pytest.fixture
def repository(cassandra_session) -> CassandraUrlRepository:
    return CassandraUrlRepository(cassandra_session)


@pytest.fixture
def make_client(app_settings):
    clients = []

    def make(*keys, **options) -> TestClient:
        app = create_app(app_settings, key_client=StubKeyClient(keys))
        client = TestClient(app, **options)
        client.__enter__()
        clients.append(client)
        return client

    yield make
    for client in clients:
        client.__exit__(None, None, None)


def create(client: TestClient, body=None, headers=None):
    return client.post(
        "/api/url",
        json={"longUrl": LONG_URL} if body is None else body,
        headers={"X-User-Id": "123"} if headers is None else headers,
    )


def test_t3_9_a_valid_request_returns_201_and_stores_the_row(make_client, repository):
    code = new_code()

    response = create(make_client(code))

    assert response.status_code == 201
    body = response.json()
    assert body.keys() == {"userId", "longUrl", "shortUrl", "createdAt"}
    assert body["userId"] == 123
    assert body["longUrl"] == LONG_URL
    assert body["shortUrl"] == f"http://localhost:8000/{code}"
    stored = repository.find_by_code(code)
    assert (stored.created_by, stored.long_url) == (123, LONG_URL)
    assert datetime.fromisoformat(body["createdAt"]) == stored.created_at
    assert body["createdAt"] == stored.created_at.isoformat(sep=" ", timespec="milliseconds")


def test_t3_10_the_same_long_url_twice_gives_two_codes(make_client):
    client = make_client(new_code(), new_code())

    first, second = create(client), create(client)

    assert first.json()["shortUrl"] != second.json()["shortUrl"]


def assert_error(response, status: int, code: str) -> None:
    assert response.status_code == status
    assert response.json().keys() == {"error"}
    assert response.json()["error"].keys() == {"code", "message"}
    assert response.json()["error"]["code"] == code


def test_t3_11_an_existing_code_returns_503_and_the_row_is_unchanged(make_client, repository):
    taken, unused = new_code(), new_code()
    client = make_client(taken, taken, unused)
    create(client, {"longUrl": "https://first.example"})

    response = create(client, {"longUrl": "https://second.example"})

    assert_error(response, 503, "SERVICE_UNAVAILABLE")
    assert repository.find_by_code(taken).long_url == "https://first.example"
    assert repository.find_by_code(unused) is None  # The next key was not used.


def test_t3_13_a_database_failure_returns_503(make_client):
    client = make_client(new_code())
    client.app.state.cassandra_session.shutdown()

    assert_error(create(client), 503, "SERVICE_UNAVAILABLE")


def test_t3_14_a_key_service_failure_returns_503(make_client):
    client = make_client(KeyServiceError())

    assert_error(create(client), 503, "SERVICE_UNAVAILABLE")


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"longUrl": None},
        {"longUrl": 5},
        {"longUrl": LONG_URL, "alias": "mine"},
        [LONG_URL],
        LONG_URL,
    ],
)
def test_t3_15_a_bad_body_or_unknown_field_returns_400(make_client, body):
    assert_error(create(make_client(), body), 400, "INVALID_REQUEST")


@pytest.mark.parametrize("content", [b"", b"{not json"])
def test_t3_15_a_body_that_is_not_json_returns_400(make_client, content):
    response = make_client().post(
        "/api/url",
        content=content,
        headers={"X-User-Id": "123", "Content-Type": "application/json"},
    )

    assert_error(response, 400, "INVALID_REQUEST")


@pytest.mark.parametrize(
    "user_id", [None, "", "abc", "-1", "+1", "1.5", "1_000", "9223372036854775808"]
)
def test_t3_15_a_missing_or_bad_user_id_returns_400(make_client, user_id):
    headers = {} if user_id is None else {"X-User-Id": user_id}

    assert_error(create(make_client(), headers=headers), 400, "INVALID_REQUEST")


def test_t3_15_the_largest_user_id_is_accepted(make_client):
    response = create(make_client(new_code()), headers={"X-User-Id": "9223372036854775807"})

    assert response.status_code == 201
    assert response.json()["userId"] == 9223372036854775807


def test_t3_15_an_invalid_long_url_returns_400(make_client):
    response = create(make_client(), {"longUrl": "ftp://x.com"})

    assert_error(response, 400, "INVALID_URL")
    assert response.json()["error"]["message"] == "longUrl must use http or https"


def test_t3_16_an_unexpected_error_returns_500_without_its_message(make_client):
    client = make_client(RuntimeError("secret detail"), raise_server_exceptions=False)

    response = create(client)

    assert_error(response, 500, "INTERNAL_ERROR")
    assert "secret" not in response.text


@pytest.mark.parametrize(
    ("method", "path", "status", "code"),
    [("get", "/api/url", 405, "METHOD_NOT_ALLOWED"), ("get", "/missing", 404, "NOT_FOUND")],
)
def test_t3_23_other_errors_use_the_error_shape(make_client, method, path, status, code):
    assert_error(make_client().request(method, path), status, code)


def test_t6_3_the_list_returns_created_urls_newest_first(make_client):
    first, second = new_code(), new_code()
    client = make_client(first, second)
    create(client, {"longUrl": "https://first.example"})
    create(client, {"longUrl": "https://second.example"})

    response = client.get("/api/urls")

    assert response.status_code == 200
    urls = response.json()["urls"]
    assert urls[0].keys() == {"longUrl", "shortUrl", "createdAt"}
    short_urls = [url["shortUrl"] for url in urls]
    assert short_urls.index(f"http://localhost:8000/{second}") < short_urls.index(
        f"http://localhost:8000/{first}"
    )
    assert {"longUrl": "https://first.example", "shortUrl": f"http://localhost:8000/{first}"}.items() <= next(
        url for url in urls if url["shortUrl"].endswith(first)
    ).items()


def test_t6_3_a_database_failure_on_the_list_returns_503(make_client):
    client = make_client()
    client.app.state.cassandra_session.shutdown()

    assert_error(client.get("/api/urls"), 503, "SERVICE_UNAVAILABLE")


def test_t6_4_the_home_page_is_served_as_html(make_client):
    response = make_client().get("/")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert "URL Shortener" in response.text
