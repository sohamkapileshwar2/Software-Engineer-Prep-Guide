from concurrent.futures import ThreadPoolExecutor

from fastapi.testclient import TestClient

from app.repositories.in_memory_note_repository import InMemoryNoteRepository
from tests.fakes import count_stored_notes

BODY = {"customer_id": "123", "author_id": 45, "note": "Hello", "tags": ["a", "b", "c"]}
KEY = {"Idempotency-Key": "7f9c2b1e-4a6d-4f0e-9c3a-2d8b5e1a6f42"}


def test_concurrent_creates_with_one_key_store_one_note(
    client: TestClient, repository: InMemoryNoteRepository
) -> None:
    """T3.17"""
    with ThreadPoolExecutor(max_workers=10) as pool:
        responses = list(
            pool.map(lambda _: client.post("/notes", json=BODY, headers=KEY), range(50))
        )

    assert {response.status_code for response in responses} == {201}
    assert len({response.json()["note_id"] for response in responses}) == 1
    # No request may see the note before its tags are linked.
    assert all(response.json()["tags"] == ["a", "b", "c"] for response in responses)
    assert count_stored_notes(repository) == 1


def test_repeating_a_key_returns_the_original_note(
    client: TestClient, repository: InMemoryNoteRepository
) -> None:
    """T3.18"""
    first = client.post("/notes", json=BODY, headers=KEY)

    changed = BODY | {"note": "Different", "tags": ["other"]}
    second = client.post("/notes", json=changed, headers=KEY)

    assert second.status_code == 201
    assert second.json() == first.json()
    assert second.headers["Location"] == first.headers["Location"]
    assert count_stored_notes(repository) == 1


def test_request_without_a_key_is_rejected(
    client: TestClient, repository: InMemoryNoteRepository
) -> None:
    """T3.19"""
    response = client.post("/notes", json=BODY)

    assert response.status_code == 400
    assert response.json()["error"]["details"] == [
        {"field": "Idempotency-Key", "message": "Header is required"}
    ]
    assert count_stored_notes(repository) == 0


def test_key_that_is_not_a_uuid_is_rejected(
    client: TestClient, repository: InMemoryNoteRepository
) -> None:
    """T3.20"""
    for key in ["", "abc", "7f9c2b1e4a6d4f0e9c3a2d8b5e1a6f42"]:
        response = client.post("/notes", json=BODY, headers={"Idempotency-Key": key})

        assert response.status_code == 400, key
        assert response.json()["error"]["details"][0]["field"] == "Idempotency-Key"

    assert count_stored_notes(repository) == 0
