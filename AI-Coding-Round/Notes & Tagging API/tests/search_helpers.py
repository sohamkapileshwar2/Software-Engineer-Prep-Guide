from fastapi.testclient import TestClient

from tests.fakes import new_key_headers


def create_note(client: TestClient, customer_id: str = "100", tags: list[str] | None = None) -> str:
    """Create a note and return its ID."""
    body = {"customer_id": customer_id, "author_id": 45, "note": "Hello", "tags": tags or []}
    response = client.post("/notes", json=body, headers=new_key_headers())
    assert response.status_code == 201, response.text
    return response.json()["note_id"]


def search(client: TestClient, **params) -> dict:
    response = client.get("/search/", params=params)
    assert response.status_code == 200, response.text
    return response.json()


def ids_in(page: dict) -> list[str]:
    return [note["note_id"] for note in page["data"]]


def collect_pages(client: TestClient, **params) -> list[list[str]]:
    """Follow next_cursor to the last page and return the note IDs of each page."""
    pages = []
    page = search(client, **params)
    while True:
        pages.append(ids_in(page))
        assert page["has_more"] == (page["next_cursor"] is not None)
        if not page["has_more"]:
            return pages
        assert len(pages) < 100, "pagination does not end"
        page = search(client, **params, cursor=page["next_cursor"])
