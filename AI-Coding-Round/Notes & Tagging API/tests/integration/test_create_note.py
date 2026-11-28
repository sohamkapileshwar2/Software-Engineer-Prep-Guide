from datetime import datetime, timezone

import time_machine
from fastapi.testclient import TestClient

from app.repositories.in_memory_note_repository import InMemoryNoteRepository
from tests.fakes import count_stored_notes, new_key_headers

VALID_BODY = {"customer_id": "123", "author_id": 45, "note": "Hello"}


@time_machine.travel(datetime(2026, 1, 15, 10, 30, tzinfo=timezone.utc), tick=False)
def test_valid_request_creates_a_note(client: TestClient) -> None:
    """T3.8"""
    body = VALID_BODY | {"note": "  Hello  ", "tags": ["First", " hello   WORLD "]}

    response = client.post("/notes", json=body, headers=new_key_headers())

    assert response.status_code == 201
    note_id =response.json()["note_id"]
    assert isinstance(note_id, str)
    assert response.headers["Location"] == f"/notes/{note_id}"
    assert response.json() == {
        "note_id": note_id,
        "customer_id": "123",
        "author_id": 45,
        "note": "Hello",
        "tags": ["first", "hello world"],
        "version": 1,
        "created_at": "2026-01-15T10:30:00Z",
        "last_modified_at": "2026-01-15T10:30:00Z",
    }


def test_missing_tags_creates_a_note_without_tags(client: TestClient) -> None:
    """T3.9"""
    response = client.post("/notes", json=VALID_BODY, headers=new_key_headers())

    assert response.status_code == 201
    assert response.json()["tags"] == []


def test_unpaired_surrogate_in_a_note_or_tag_is_rejected(
    client: TestClient, repository: InMemoryNoteRepository
) -> None:
    """T3.21"""
    headers = {"Content-Type": "application/json"} | new_key_headers()
    # Raw bytes, because the client cannot encode a lone surrogate itself.
    body = (
        rb'{"customer_id":"123","author_id":45,'
        rb'"note":"a\ud800b","tags":["ok","\udc00"]}'
    )

    response = client.post("/notes", content=body, headers=headers)

    assert response.status_code == 400
    fields = [detail["field"] for detail in response.json()["error"]["details"]]
    assert fields == ["note", "tags[1]"]
    assert count_stored_notes(repository) == 0

    emoji = rb"\ud83d" + rb"\ude00"  # a proper surrogate pair
    paired = body.replace(rb"\ud800", emoji).replace(rb"\udc00", b"fine")
    assert client.post("/notes", content=paired, headers=headers).status_code == 201


def test_wrong_types_null_tags_and_unknown_fields_are_rejected(
    client: TestClient, repository: InMemoryNoteRepository
) -> None:
    """T3.10"""
    invalid = [
        ("customer_id", 123),
        ("author_id", "45"),
        ("author_id", 1.5),
        ("author_id", True),
        ("note", 5),
        ("tags", [1]),
        ("tags", None),
        ("tags", "first"),
        ("unknown", "value"),
    ]

    for field, value in invalid:
        body = VALID_BODY | {field: value}
        response = client.post("/notes", json=body, headers=new_key_headers())

        assert response.status_code == 400, (field, value)
        error = response.json()["error"]
        assert error["code"] == "VALIDATION_ERROR"
        assert error["details"][0]["field"].startswith(field), (field, value)

    assert count_stored_notes(repository) == 0
