from fastapi.testclient import TestClient

from tests.fakes import new_key_headers

BODY = {"customer_id": "123", "author_id": 45, "note": "Hello", "tags": ["first", "second"]}


def test_reading_a_note_returns_the_same_body_as_creating_it(client: TestClient) -> None:
    """T4.1"""
    created = client.post("/notes", json=BODY, headers=new_key_headers())

    response = client.get(created.headers["Location"])

    assert response.status_code == 200
    assert response.json() == created.json()


def test_reading_an_unknown_note_returns_404(client: TestClient) -> None:
    """T4.2"""
    response = client.get("/notes/999999")

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "NOT_FOUND"


def test_reading_an_invalid_note_id_returns_400(client: TestClient) -> None:
    """T4.3"""
    for note_id in ["abc", "-1", "9223372036854775808"]:
        response = client.get(f"/notes/{note_id}")

        assert response.status_code == 400, note_id
        assert response.json()["error"]["details"][0]["field"] == "note_id"
