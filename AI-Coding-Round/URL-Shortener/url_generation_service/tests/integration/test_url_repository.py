import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime, timezone

import pytest

from app.domain.url import Url
from app.errors import WriteOutcomeUnknown
from app.repositories.cassandra_url_repository import CassandraUrlRepository


@pytest.fixture
def repository(cassandra_session) -> CassandraUrlRepository:
    return CassandraUrlRepository(cassandra_session)


def make_url(short_code: str | None = None, external_id: int = 1) -> Url:
    return Url(
        # A new code per test, so tests do not see each other's rows.
        short_code=short_code or uuid.uuid4().hex[:7],
        external_id=external_id,
        created_by=123,
        # Cassandra keeps milliseconds only.
        created_at=datetime(2026, 10, 9, 12, 12, 22, 345000, tzinfo=timezone.utc),
        long_url=f"https://example.com/{external_id}",
    )


def test_t2_5_concurrent_inserts_of_one_code_apply_at_most_once(repository):
    writers = 10
    first = make_url()
    urls = [make_url(first.short_code, external_id) for external_id in range(writers)]
    start = threading.Barrier(writers)

    def insert(url: Url) -> bool | None:
        start.wait()
        try:
            return repository.insert_if_absent(url)
        except WriteOutcomeUnknown:
            return None

    with ThreadPoolExecutor(max_workers=writers) as executor:
        outcomes = list(executor.map(insert, urls))

    winners = [url for url, applied in zip(urls, outcomes) if applied]
    assert len(winners) <= 1
    if None not in outcomes:
        assert len(winners) == 1
    if winners:
        assert repository.find_by_code(first.short_code) == winners[0]


def test_t2_6_rejected_insert_leaves_the_original_row_unchanged(repository):
    original = make_url(external_id=1)
    assert repository.insert_if_absent(original) is True

    other = replace(original, external_id=2, created_by=999, long_url="https://other.example")

    assert repository.insert_if_absent(other) is False
    assert repository.find_by_code(original.short_code) == original


def test_t2_7_find_returns_the_stored_fields(repository):
    url = make_url(external_id=7_234_881_920_012_345)
    repository.insert_if_absent(url)

    found = repository.find_by_code(url.short_code)

    assert found == url
    assert found.created_at.tzinfo == timezone.utc


def test_t2_7_find_returns_nothing_for_an_unknown_code(repository):
    assert repository.find_by_code(uuid.uuid4().hex[:7]) is None


def test_t6_2_list_returns_stored_urls_and_honours_the_limit(repository):
    urls = [make_url(external_id=n) for n in range(1, 4)]
    for url in urls:
        assert repository.insert_if_absent(url)

    listed = repository.list_urls(10_000)

    assert {url for url in urls} <= set(listed)
    assert len(repository.list_urls(2)) == 2
