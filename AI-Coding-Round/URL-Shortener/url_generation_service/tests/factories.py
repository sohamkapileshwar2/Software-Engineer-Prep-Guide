"""Stubs and builders for unit tests."""

import threading
from collections.abc import Sequence
from datetime import datetime, timezone

from app.clients.cache import CachedUrl
from app.domain.url import Url
from app.services.redirect_service import RedirectService
from app.services.url_service import UrlService

OWN_HOST = "sho.rt"


class StubKeyClient:
    """Hands out the given keys in order. An exception in the list is raised."""

    def __init__(self, keys: Sequence[str | Exception]) -> None:
        self._keys = list(keys)
        self.call_count = 0

    def get_key(self) -> str:
        self.call_count += 1
        key = self._keys.pop(0)
        if isinstance(key, Exception):
            raise key
        return key


class StubUrlRepository:
    def __init__(self, urls: Sequence[Url] = (), error: Exception | None = None) -> None:
        self.urls = {url.short_code: url for url in urls}
        self.error = error
        self.insert_count = 0

    def insert_if_absent(self, url: Url) -> bool:
        self.insert_count += 1
        if self.error:
            raise self.error
        if url.short_code in self.urls:
            return False
        self.urls[url.short_code] = url
        return True

    def find_by_code(self, short_code: str) -> Url | None:
        if self.error:
            raise self.error
        return self.urls.get(short_code)

    def list_urls(self, limit: int) -> list[Url]:
        if self.error:
            raise self.error
        return list(self.urls.values())[:limit]


class StubIdGenerator:
    def __init__(self) -> None:
        self._last = 0

    def next_id(self) -> int:
        self._last += 1
        return self._last


def make_url_service(
    keys: Sequence[str | Exception] = ("abc1234",),
    repository: StubUrlRepository | None = None,
) -> tuple[UrlService, StubUrlRepository, StubKeyClient]:
    repository = repository or StubUrlRepository()
    key_client = StubKeyClient(keys)
    service = UrlService(repository, key_client, StubIdGenerator(), OWN_HOST)
    return service, repository, key_client


def make_url(short_code: str = "abc1234", long_url: str = "https://excalidraw.com") -> Url:
    return Url(
        short_code=short_code,
        external_id=42,
        created_by=123,
        created_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
        long_url=long_url,
    )


class StubCache:
    def __init__(self) -> None:
        self.entries: dict[str, CachedUrl] = {}

    def get(self, short_code: str) -> CachedUrl | None:
        return self.entries.get(short_code)

    def put(self, short_code: str, url: CachedUrl) -> None:
        self.entries[short_code] = url


class FailingCache:
    """A cache that is down. Like the real one, it reports misses and drops writes."""

    def get(self, short_code: str) -> CachedUrl | None:
        return None

    def put(self, short_code: str, url: CachedUrl) -> None:
        pass


class StubPublisher:
    """Records published URL IDs. With an error, every publish raises it."""

    def __init__(self, error: Exception | None = None) -> None:
        self.published: list[int] = []
        self.error = error

    def publish_click(self, url_id: int) -> None:
        if self.error:
            raise self.error
        self.published.append(url_id)


def make_redirect_service(
    repository: StubUrlRepository | None = None,
    cache: StubCache | None = None,
    max_concurrent_lookups: int = 10,
    publisher: StubPublisher | None = None,
) -> RedirectService:
    return RedirectService(
        repository or StubUrlRepository(),
        cache if cache is not None else StubCache(),
        publisher if publisher is not None else StubPublisher(),
        max_concurrent_lookups,
    )


class StubClickRepository:
    """Adds up clicks. `failures` maps a URL ID to how many calls fail before one works."""

    def __init__(self, failures: dict[int, int] | None = None) -> None:
        self.counts: dict[int, int] = {}
        self.calls: list[tuple[int, int]] = []
        self.failures = dict(failures or {})
        self._lock = threading.Lock()

    def add_clicks(self, url_id: int, delta: int) -> None:
        with self._lock:
            self.calls.append((url_id, delta))
            if self.failures.get(url_id, 0) > 0:
                self.failures[url_id] -= 1
                raise RuntimeError("increment failed")
            self.counts[url_id] = self.counts.get(url_id, 0) + delta

    def get_click_count(self, url_id: int) -> int:
        return self.counts.get(url_id, 0)
