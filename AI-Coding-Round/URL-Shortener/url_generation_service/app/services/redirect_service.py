import logging
import threading
from concurrent.futures import Future

from app.clients.cache import CachedUrl, UrlCache
from app.clients.event_publisher import EventPublisher
from app.errors import RedirectUnavailable, UrlNotFound
from app.repositories.interfaces import UrlRepository

logger = logging.getLogger(__name__)


class RedirectService:
    def __init__(
        self,
        repository: UrlRepository,
        cache: UrlCache,
        publisher: EventPublisher,
        max_concurrent_lookups: int,
    ) -> None:
        self._repository = repository
        self._cache = cache
        self._publisher = publisher
        self._lookup_slots = threading.BoundedSemaphore(max_concurrent_lookups)
        self._lock = threading.Lock()
        self._in_flight: dict[str, Future[CachedUrl]] = {}

    def resolve(self, short_code: str) -> CachedUrl:
        """Raises UrlNotFound or RedirectUnavailable."""
        url = self._cache.get(short_code)
        if url is None:
            url = self._lookup_once(short_code)
        self._publish_click(url)
        return url

    def _publish_click(self, url: CachedUrl) -> None:
        # A redirect never fails or waits because of click tracking.
        try:
            self._publisher.publish_click(url.external_id)
        except Exception:
            logger.debug("Click event not published for URL %s", url.external_id, exc_info=True)

    def _lookup_once(self, short_code: str) -> CachedUrl:
        """Concurrent misses for one code share one database query."""
        with self._lock:
            shared = self._in_flight.get(short_code)
            is_leader = shared is None
            if is_leader:
                shared = self._in_flight[short_code] = Future()
        if not is_leader:
            return shared.result()

        try:
            result = self._query(short_code)
        except BaseException as error:
            self._finish(short_code)
            shared.set_exception(error)
            raise
        self._finish(short_code)
        shared.set_result(result)
        return result

    def _finish(self, short_code: str) -> None:
        # Removed before waiters wake, so the next request starts a new query.
        with self._lock:
            del self._in_flight[short_code]

    def _query(self, short_code: str) -> CachedUrl:
        if not self._lookup_slots.acquire(blocking=False):
            raise RedirectUnavailable("Too many concurrent database lookups")
        try:
            url = self._repository.find_by_code(short_code)
        except Exception as error:
            raise RedirectUnavailable(short_code) from error
        finally:
            self._lookup_slots.release()
        if url is None:
            raise UrlNotFound(short_code)  # Not cached.
        cached = CachedUrl(external_id=url.external_id, long_url=url.long_url)
        self._cache.put(short_code, cached)
        return cached
