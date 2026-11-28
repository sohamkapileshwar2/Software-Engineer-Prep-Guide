import json

from fastapi.testclient import TestClient

from tests.fakes import new_key_headers

BODY = json.dumps({"customer_id": "123", "author_id": 45, "note": "Hello"}).encode()
JSON_HEADERS = {"Content-Type": "application/json"}
MAX_BODY_BYTES = 64 * 1024


def test_body_over_64_kb_is_rejected(client: TestClient) -> None:
    """T3.12"""
    # Trailing whitespace is valid JSON, so only the size differs.
    at_limit = BODY.ljust(MAX_BODY_BYTES)
    over_limit = BODY.ljust(MAX_BODY_BYTES + 1)

    accepted = client.post("/notes", content=at_limit, headers=JSON_HEADERS | new_key_headers())
    rejected = client.post("/notes", content=over_limit, headers=JSON_HEADERS)

    assert accepted.status_code == 201
    assert rejected.status_code == 413
    assert rejected.json()["error"]["code"] == "PAYLOAD_TOO_LARGE"


def test_wrong_or_missing_content_type_is_rejected(client: TestClient) -> None:
    """T3.13"""
    for headers in [{"Content-Type": "text/plain"}, {}]:
        response = client.post("/notes", content=BODY, headers=headers)

        assert response.status_code == 415, headers
        assert response.json()["error"]["code"] == "UNSUPPORTED_MEDIA_TYPE"

    with_charset = {"Content-Type": "application/json; charset=utf-8"} | new_key_headers()
    assert client.post("/notes", content=BODY, headers=with_charset).status_code == 201


def test_malformed_json_returns_the_error_envelope(client: TestClient) -> None:
    """T3.14"""
    for content in [b"{bad", b"\xff\xfe\xfa"]:
        response = client.post("/notes", content=content, headers=JSON_HEADERS)

        assert response.status_code == 400, content
        error = response.json()["error"]
        assert error["code"] == "VALIDATION_ERROR"
        assert error["details"] == []
