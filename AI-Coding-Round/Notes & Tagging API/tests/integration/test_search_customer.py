from datetime import datetime, timezone

import time_machine
from fastapi.testclient import TestClient

from tests.search_helpers import collect_pages, create_note, ids_in, search


def test_only_the_customers_notes_are_returned_newest_first(client: TestClient) -> None:
    """T5.1"""
    with time_machine.travel(datetime(2026, 1, 15, tzinfo=timezone.utc), tick=False) as clock:
        older = create_note(client, customer_id="100")
        create_note(client, customer_id="200")
        clock.shift(60)
        newer = create_note(client, customer_id="100")

    page = search(client, customer_id="100")

    assert ids_in(page) == [newer, older]
    assert page["data"][0] == client.get(f"/notes/{newer}").json()


def test_page_boundaries(client: TestClient) -> None:
    """T5.2"""
    # (customer, number of notes, expected page size, expected has_more) with limit 2
    cases = [("200", 0, 0, False), ("201", 1, 1, False), ("202", 2, 2, False), ("203", 3, 2, True)]

    for customer_id, count, page_size, has_more in cases:
        newest_first = [create_note(client, customer_id) for _ in range(count)][::-1]

        page = search(client, customer_id=customer_id, limit=2)

        assert ids_in(page) == newest_first[:page_size], count
        assert page["has_more"] is has_more, count
        assert page["next_cursor"] == (newest_first[2] if has_more else None), count

    for _ in range(11):
        create_note(client, customer_id="300")
    default_page = search(client, customer_id="300")
    assert len(default_page["data"]) == 10
    assert default_page["has_more"] is True


@time_machine.travel(datetime(2026, 1, 15, tzinfo=timezone.utc), tick=False)
def test_notes_with_the_same_time_page_in_numeric_id_order(client: TestClient) -> None:
    """T5.3"""
    # IDs "1" to "11": compared as text, "9" would wrongly come before "11".
    note_ids = [create_note(client) for _ in range(11)]

    pages = collect_pages(client, customer_id="100", limit=3)

    assert [note_id for page in pages for note_id in page] == note_ids[::-1]
    assert [len(page) for page in pages] == [3, 3, 3, 2]


def test_note_created_while_paging_does_not_appear_in_later_pages(client: TestClient) -> None:
    """T5.4"""
    oldest = create_note(client)
    create_note(client)
    first_page = search(client, customer_id="100", limit=1)

    created_while_paging = create_note(client)
    next_page = search(client, customer_id="100", limit=10, cursor=first_page["next_cursor"])

    assert ids_in(next_page) == [oldest]
    assert ids_in(search(client, customer_id="100"))[0] == created_while_paging


def test_invalid_limit_or_cursor_is_rejected(client: TestClient) -> None:
    """T5.5"""
    create_note(client)
    invalid = [
        ("limit", "0"),
        ("limit", "101"),
        ("limit", "-1"),
        ("limit", "1.5"),
        ("limit", "abc"),
        ("limit", ""),
        ("cursor", "abc"),
        ("cursor", ""),
        ("cursor", "9223372036854775808"),
        ("cursor", "999999"),  # well formed, but no such note
    ]

    for field, value in invalid:
        response = client.get("/search/", params={"customer_id": "100", field: value})

        assert response.status_code == 400, (field, value)
        assert response.json()["error"]["details"][0]["field"] == field, (field, value)

    for limit in ["1", "100"]:
        assert client.get("/search/", params={"limit": limit}).status_code == 200, limit
