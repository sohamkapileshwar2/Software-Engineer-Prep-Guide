import httpx2
import pytest

from app.clients.key_client import HttpKeyClient
from app.errors import KeyServiceError


def make_client(handler) -> HttpKeyClient:
    transport = httpx2.MockTransport(handler)
    return HttpKeyClient(httpx2.Client(base_url="http://keys.test", transport=transport))


def respond(*args, **kwargs) -> HttpKeyClient:
    return make_client(lambda request: httpx2.Response(*args, **kwargs))


def test_t3_18_a_200_response_gives_the_key():
    requests = []

    def handler(request):
        requests.append((request.method, str(request.url)))
        return httpx2.Response(200, json={"uniqueKey": "A882HA2"})

    assert make_client(handler).get_key() == "A882HA2"
    assert requests == [("POST", "http://keys.test/key")]


@pytest.mark.parametrize("status", [201, 404, 500, 503])
def test_t3_18_another_status_raises(status):
    client = respond(status, json={"uniqueKey": "A882HA2"})

    with pytest.raises(KeyServiceError):
        client.get_key()


@pytest.mark.parametrize("error", [httpx2.ConnectError, httpx2.ReadTimeout])
def test_t3_18_a_connection_failure_or_timeout_raises(error):
    def handler(request):
        raise error("failed", request=request)

    with pytest.raises(KeyServiceError):
        make_client(handler).get_key()


@pytest.mark.parametrize(
    "body",
    [
        b"",
        b"not json",
        b"[]",
        b'"A882HA2"',
        b"{}",
        b'{"uniqueKey": null}',
        b'{"uniqueKey": 1234567}',
        b'{"uniqueKey": "short"}',
        b'{"uniqueKey": "toolong12"}',
        b'{"uniqueKey": "abc/123"}',
    ],
)
def test_t3_18_a_malformed_body_raises(body):
    client = respond(200, content=body)

    with pytest.raises(KeyServiceError):
        client.get_key()
