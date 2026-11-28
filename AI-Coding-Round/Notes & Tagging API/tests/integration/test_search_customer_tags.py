from fastapi.testclient import TestClient

from tests.search_helpers import create_note, ids_in, search


def test_note_with_only_some_of_the_searched_tags_is_excluded(client: TestClient) -> None:
    """T5.7"""
    both = create_note(client, tags=["second", "test", "extra"])
    create_note(client, tags=["second"])
    create_note(client, tags=["test"])
    create_note(client)

    page = search(client, customer_id="100", tag=["second", "test"])

    assert ids_in(page) == [both]
    # A returned note carries all its tags, not only the searched ones.
    assert page["data"][0]["tags"] == ["second", "test", "extra"]


def test_case_and_whitespace_variants_of_a_search_tag_match(client: TestClient) -> None:
    """T5.8"""
    note_id = create_note(client, tags=["Hello World"])

    page = search(client, customer_id="100", tag=["  HELLO    world ", "hello world"])

    assert ids_in(page) == [note_id]


def test_no_matches_returns_an_empty_page(client: TestClient) -> None:
    """T5.9"""
    create_note(client, tags=["first"])

    page = search(client, customer_id="100", tag="missing")

    assert page == {"has_more": False, "next_cursor": None, "data": []}


def test_more_than_50_search_tags_is_rejected(client: TestClient) -> None:
    """T5.10"""
    tags = [f"tag{number}" for number in range(51)]

    accepted = client.get("/search/", params={"customer_id": "100", "tag": tags[:50]})
    rejected = client.get("/search/", params={"customer_id": "100", "tag": tags})

    assert accepted.status_code == 200
    assert rejected.status_code == 400
    assert rejected.json()["error"]["details"][0]["field"] == "tag"


def test_cursor_note_that_no_longer_matches_still_positions_the_page(client: TestClient) -> None:
    """T5.11"""
    oldest = create_note(client, tags=["vip"])
    middle = create_note(client, tags=["vip"])
    create_note(client, tags=["vip"])
    first_page = search(client, customer_id="100", tag="vip", limit=1)
    assert first_page["next_cursor"] == middle

    client.patch(f"/notes/{middle}", json={"tags": [], "version": 1})
    next_page = search(client, customer_id="100", tag="vip", limit=1, cursor=middle)

    assert ids_in(next_page) == [oldest]
    assert next_page["has_more"] is False


def test_search_reflects_a_tag_update_immediately(client: TestClient) -> None:
    """T5.12"""
    note_id = create_note(client, tags=["old"])

    client.patch(f"/notes/{note_id}", json={"tags": ["new"], "version": 1})

    assert ids_in(search(client, customer_id="100", tag="old")) == []
    assert ids_in(search(client, customer_id="100", tag="new")) == [note_id]
