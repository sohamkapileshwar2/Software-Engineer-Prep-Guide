import logging
from datetime import datetime, timezone

from app.clients.key_client import KeyClient
from app.domain.url import Url
from app.domain.validation import validate_long_url
from app.errors import ShortCodeUnavailable, UrlListUnavailable, UrlStoreUnavailable
from app.id_generator import IdGenerator
from app.repositories.interfaces import UrlRepository

logger = logging.getLogger(__name__)

MAX_LISTED_URLS = 500


class UrlService:
    def __init__(
        self,
        repository: UrlRepository,
        key_client: KeyClient,
        id_generator: IdGenerator,
        own_host: str,
    ) -> None:
        self._repository = repository
        self._key_client = key_client
        self._id_generator = id_generator
        self._own_host = own_host

    def create(self, user_id: int, long_url: str) -> Url:
        validate_long_url(long_url, self._own_host)
        external_id = self._id_generator.next_id()
        created_at = _now_in_milliseconds()

        url = Url(
            short_code=self._key_client.get_key(),
            external_id=external_id,
            created_by=user_id,
            created_at=created_at,
            long_url=long_url,
        )
        if not self._insert(url):
            # The existing row is left unchanged. Reaching this means the key
            # service handed out a code that is already stored.
            logger.warning("Short code %s is already in use", url.short_code)
            raise ShortCodeUnavailable(url.short_code)
        return url

    def list_urls(self) -> list[Url]:
        """Newest first. Past MAX_LISTED_URLS rows, which rows are listed is not defined."""
        try:
            urls = self._repository.list_urls(MAX_LISTED_URLS)
        except Exception as error:
            raise UrlListUnavailable() from error
        return sorted(urls, key=lambda url: url.created_at, reverse=True)

    def _insert(self, url: Url) -> bool:
        try:
            return self._repository.insert_if_absent(url)
        # The row may or may not exist after any failure, so the key is not reused.
        except Exception as error:
            raise UrlStoreUnavailable(url.short_code) from error


def _now_in_milliseconds() -> datetime:
    # Cassandra keeps milliseconds, so the response matches the stored row.
    now = datetime.now(timezone.utc)
    return now.replace(microsecond=now.microsecond // 1000 * 1000)
