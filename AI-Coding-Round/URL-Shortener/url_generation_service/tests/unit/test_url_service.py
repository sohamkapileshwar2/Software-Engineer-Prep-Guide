from dataclasses import replace
from datetime import datetime, timezone

import pytest

from app.domain.url import Url
from app.errors import (
    InvalidLongUrl,
    KeyServiceError,
    ShortCodeUnavailable,
    UrlListUnavailable,
    UrlStoreUnavailable,
    WriteOutcomeUnknown,
)
from tests.factories import StubUrlRepository, make_url, make_url_service

LONG_URL = "https://example.com/page"


def existing_url(short_code: str) -> Url:
    return Url(short_code, 999, 1, datetime(2026, 1, 1, tzinfo=timezone.utc), "https://old.example")


def test_t3_9_create_stores_and_returns_the_url():
    service, repository, _ = make_url_service(["abc1234"])
    before = datetime.now(timezone.utc)

    url = service.create(123, LONG_URL)

    after = datetime.now(timezone.utc)
    assert (url.short_code, url.created_by, url.long_url) == ("abc1234", 123, LONG_URL)
    assert url.external_id == 1
    assert url.created_at.tzinfo == timezone.utc
    assert url.created_at.microsecond % 1000 == 0
    # Truncating to milliseconds can move the time just before `before`.
    assert before.replace(microsecond=before.microsecond // 1000 * 1000) <= url.created_at <= after
    assert repository.urls == {"abc1234": url}


def test_t3_9_an_invalid_url_uses_no_key_and_stores_nothing():
    service, repository, key_client = make_url_service()

    with pytest.raises(InvalidLongUrl):
        service.create(123, "ftp://example.com")

    assert key_client.call_count == 0
    assert repository.urls == {}


def test_t3_10_the_same_long_url_twice_gives_two_codes():
    service, _, _ = make_url_service(["aaaaaaa", "bbbbbbb"])

    first = service.create(123, LONG_URL)
    second = service.create(123, LONG_URL)

    assert first.short_code != second.short_code
    assert first.external_id != second.external_id


def test_t3_11_an_existing_code_raises_short_code_unavailable_without_a_retry():
    original = existing_url("taken00")
    repository = StubUrlRepository([original])
    service, _, key_client = make_url_service(["taken00", "free000"], repository)

    with pytest.raises(ShortCodeUnavailable):
        service.create(123, LONG_URL)

    assert key_client.call_count == 1
    assert repository.insert_count == 1
    assert repository.urls == {"taken00": original}


@pytest.mark.parametrize("error", [WriteOutcomeUnknown(), ConnectionError(), RuntimeError()])
def test_t3_13_an_insert_failure_is_not_retried(error):
    repository = StubUrlRepository(error=error)
    service, _, key_client = make_url_service(["abc1234", "def5678"], repository)

    with pytest.raises(UrlStoreUnavailable):
        service.create(123, LONG_URL)

    assert key_client.call_count == 1
    assert repository.insert_count == 1


def test_t3_14_a_key_service_failure_stores_nothing():
    service, repository, _ = make_url_service([KeyServiceError()])

    with pytest.raises(KeyServiceError):
        service.create(123, LONG_URL)

    assert repository.insert_count == 0


def test_t6_1_urls_are_listed_newest_first():
    older, newer = make_url("aaaaaaa"), make_url("bbbbbbb")
    older = replace(older, created_at=datetime(2026, 1, 1, tzinfo=timezone.utc))
    newer = replace(newer, created_at=datetime(2026, 2, 1, tzinfo=timezone.utc))
    service, _, _ = make_url_service(repository=StubUrlRepository([older, newer]))

    assert [url.short_code for url in service.list_urls()] == ["bbbbbbb", "aaaaaaa"]


def test_t6_1_a_listing_failure_raises_unavailable():
    service, _, _ = make_url_service(repository=StubUrlRepository(error=RuntimeError("down")))

    with pytest.raises(UrlListUnavailable):
        service.list_urls()
