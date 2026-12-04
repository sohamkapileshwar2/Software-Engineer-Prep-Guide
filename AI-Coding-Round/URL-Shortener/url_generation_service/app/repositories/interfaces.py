from typing import Protocol

from app.domain.url import Url


class UrlRepository(Protocol):
    def insert_if_absent(self, url: Url) -> bool:
        """Store the URL if its short code is unused, and report whether it was stored.

        Raises WriteOutcomeUnknown when the write is not confirmed.
        """
        ...

    def find_by_code(self, short_code: str) -> Url | None: ...

    def list_urls(self, limit: int) -> list[Url]:
        """Return up to `limit` URLs in no particular order."""
        ...


class ClickRepository(Protocol):
    def add_clicks(self, url_id: int, delta: int) -> None: ...

    def get_click_count(self, url_id: int) -> int:
        """Return the click count, which is 0 for a URL with no clicks."""
        ...
