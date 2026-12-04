"""Stubs and builders for unit tests."""

from collections.abc import Sequence

from app.domain.url import Url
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
        return self.urls.get(short_code)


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
