import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

import pytest
import time_machine
from fastapi.testclient import TestClient

from app.domain.note import Note
from app.repositories.in_memory_note_repository import InMemoryNoteRepository
from tests.fakes import new_key_headers

BODY = {"customer_id": "123", "author_id": 45, "note": "Hello", "tags": ["first"]}


class SlowReadRepository(InMemoryNoteRepository):
    """Pauses after reading a note, so unprotected updates would overlap."""

    def get_note(self, external_id: str) -> Note | None:
        note = super().get_note(external_id)
        time.sleep(0.05)
        return note


@pytest.fixture
def repository() -> InMemoryNoteRepository:
    return SlowReadRepository()


def create_note(client: TestClient) -> dict:
    return client.post("/notes", json=BODY, headers=new_key_headers()).json()


def test_of_two_concurrent_updates_one_succeeds_and_one_conflicts(client: TestClient) -> None:
    """T4.4"""
    url = f"/notes/{create_note(client)['note_id']}"
    bodies = [{"tags": ["left"], "version": 1}, {"tags": ["right"], "version": 1}]

    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(lambda body: client.patch(url, json=body), bodies))

    assert sorted(response.status_code for response in responses) == [200, 409]
    winner, loser = sorted(responses, key=lambda response: response.status_code)
    assert loser.json()["error"]["code"] == "VERSION_CONFLICT"
    stored = client.get(url).json()
    assert stored == winner.json()
    assert stored["version"] == 2


def test_update_replaces_tags_and_increments_the_version(client: TestClient) -> None:
    """T4.5"""
    with time_machine.travel(datetime(2026, 1, 15, 10, 30, tzinfo=timezone.utc), tick=False) as clock:
        created = create_note(client)
        url = f"/notes/{created['note_id']}"
        clock.move_to(datetime(2026, 1, 15, 11, 0, tzinfo=timezone.utc))

        response = client.patch(url, json={"tags": [" Second ", "test", "TEST"], "version": 1})

    assert response.status_code == 200
    assert response.json() == created | {
        "tags": ["second", "test"],
        "version": 2,
        "last_modified_at": "2026-01-15T11:00:00Z",
    }
    assert client.get(url).json() == response.json()


def test_empty_list_clears_all_tags(client: TestClient) -> None:
    """T4.6"""
    url = f"/notes/{create_note(client)['note_id']}"

    response = client.patch(url, json={"tags": [], "version": 1})

    assert response.status_code == 200
    assert response.json()["tags"] == []
    assert client.get(url).json()["tags"] == []


def test_missing_or_null_fields_are_rejected(client: TestClient) -> None:
    """T4.7"""
    created = create_note(client)
    url = f"/notes/{created['note_id']}"
    invalid = [
        ({"version": 1}, "tags"),
        ({"tags": ["a"]}, "version"),
        ({"tags": None, "version": 1}, "tags"),
    ]

    for body, field in invalid:
        response = client.patch(url, json=body)

        assert response.status_code == 400, body
        assert response.json()["error"]["details"][0]["field"] == field, body

    assert client.get(url).json() == created


def test_updating_an_unknown_note_returns_404(client: TestClient) -> None:
    """T4.8"""
    response = client.patch("/notes/999999", json={"tags": [], "version": 1})

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "NOT_FOUND"
