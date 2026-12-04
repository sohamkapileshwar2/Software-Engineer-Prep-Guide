import threading

import pytest

from app.clients.cache import CachedUrl
from app.errors import RedirectUnavailable, UrlNotFound
from tests.factories import StubCache, StubUrlRepository, make_redirect_service, make_url


def test_t4_1_a_known_code_resolves_and_fills_the_cache():
    cache = StubCache()
    service = make_redirect_service(StubUrlRepository([make_url()]), cache)

    assert service.resolve("abc1234") == CachedUrl(42, "https://excalidraw.com")
    assert cache.entries["abc1234"] == CachedUrl(42, "https://excalidraw.com")


def test_t4_2_an_unknown_code_raises_and_is_not_cached():
    cache = StubCache()
    service = make_redirect_service(cache=cache)

    with pytest.raises(UrlNotFound):
        service.resolve("zzzzzzz")
    assert cache.entries == {}


def test_t4_5_a_cache_hit_does_not_query_the_database():
    cache = StubCache()
    cache.entries["abc1234"] = CachedUrl(42, "https://cached.example")
    repository = StubUrlRepository(error=RuntimeError("must not be called"))

    assert make_redirect_service(repository, cache).resolve("abc1234").long_url == "https://cached.example"


def test_t4_10_a_database_failure_raises_unavailable():
    service = make_redirect_service(StubUrlRepository(error=RuntimeError("down")))

    with pytest.raises(RedirectUnavailable):
        service.resolve("abc1234")


class BlockingRepository:
    """Holds every lookup until released, and counts them."""

    def __init__(self, url=None, error: Exception | None = None) -> None:
        self.url = url
        self.error = error
        self.started = threading.Event()
        self.release = threading.Event()
        self.call_count = 0

    def find_by_code(self, short_code):
        self.call_count += 1
        self.started.set()
        assert self.release.wait(5)
        if self.error:
            raise self.error
        return self.url


def run_in_threads(count, target):
    outcomes = []

    def run():
        try:
            outcomes.append(target())
        except Exception as error:
            outcomes.append(error)

    threads = [threading.Thread(target=run) for _ in range(count)]
    for thread in threads:
        thread.start()
    return threads, outcomes


def wait_for_waiters(threads_alive_count_at_least, threads):
    # Waiters have joined once every thread has started and the leader is blocked.
    for thread in threads:
        thread.join(0.2)
    assert sum(t.is_alive() for t in threads) >= threads_alive_count_at_least


def test_t4_6_concurrent_misses_for_one_code_cause_one_query():
    repository = BlockingRepository(make_url())
    service = make_redirect_service(repository)

    threads, outcomes = run_in_threads(5, lambda: service.resolve("abc1234"))
    assert repository.started.wait(5)
    wait_for_waiters(5, threads)
    repository.release.set()
    for thread in threads:
        thread.join(5)

    assert repository.call_count == 1
    assert outcomes == [CachedUrl(42, "https://excalidraw.com")] * 5


def test_t4_7_a_failed_shared_query_fails_every_waiter_and_the_next_request_retries():
    repository = BlockingRepository(error=RuntimeError("down"))
    service = make_redirect_service(repository)

    threads, outcomes = run_in_threads(4, lambda: service.resolve("abc1234"))
    assert repository.started.wait(5)
    wait_for_waiters(4, threads)
    repository.release.set()
    for thread in threads:
        thread.join(5)

    assert repository.call_count == 1
    assert len(outcomes) == 4
    assert all(isinstance(outcome, RedirectUnavailable) for outcome in outcomes)

    repository.error = None
    repository.url = make_url()
    assert service.resolve("abc1234").external_id == 42
    assert repository.call_count == 2


def test_t4_9_lookups_over_the_concurrency_limit_raise_unavailable():
    repository = BlockingRepository(make_url())
    service = make_redirect_service(repository, max_concurrent_lookups=1)

    threads, _ = run_in_threads(1, lambda: service.resolve("abc1234"))
    assert repository.started.wait(5)

    with pytest.raises(RedirectUnavailable):
        service.resolve("other12")
    assert repository.call_count == 1

    repository.release.set()
    threads[0].join(5)
    # The slot is free again.
    assert service.resolve("other12").external_id == 42


def test_t4_9_a_failed_lookup_releases_its_slot():
    repository = StubUrlRepository(error=RuntimeError("down"))
    service = make_redirect_service(repository, max_concurrent_lookups=1)

    for _ in range(3):
        with pytest.raises(RedirectUnavailable) as error:
            service.resolve("abc1234")
        assert str(error.value) == "abc1234"  # A database failure, not the limit.
