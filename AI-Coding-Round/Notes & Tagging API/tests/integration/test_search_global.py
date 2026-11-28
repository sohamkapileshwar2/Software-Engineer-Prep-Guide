from fastapi.testclient import TestClient

from tests.search_helpers import collect_pages, create_note, ids_in, search


def test_tag_search_across_customers_requires_all_normalized_tags(client: TestClient) -> None:
    """T5.16"""
    first = create_note(client, customer_id="100", tags=["VIP", "follow  up"])
    second = create_note(client, customer_id="200", tags=["vip", "Follow Up", "extra"])
    create_note(client, customer_id="300", tags=["vip"])

    page = search(client, tag=[" Vip ", "FOLLOW UP"])

    assert ids_in(page) == [second, first]


def test_search_without_filters_returns_all_notes_newest_first(client: TestClient) -> None:
    """T5.17"""
    note_ids = [create_note(client, customer_id) for customer_id in ["100", "200", "300"]]

    page = search(client)

    assert ids_in(page) == note_ids[::-1]
    assert page["data"][0] == client.get(f"/notes/{note_ids[-1]}").json()


def test_pagination_across_customers_has_no_gaps_or_repeats(client: TestClient) -> None:
    """T5.18"""
    note_ids = [create_note(client, str(100 + number), tags=["vip"]) for number in range(5)]

    for filters in [{}, {"tag": "vip"}]:
        pages = collect_pages(client, limit=2, **filters)

        assert [len(page) for page in pages] == [2, 2, 1], filters
        assert [note_id for page in pages for note_id in page] == note_ids[::-1], filters
