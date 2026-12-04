import json
import logging
import random
from dataclasses import dataclass
from typing import Protocol

import redis

logger = logging.getLogger(__name__)

# Entries expire up to this fraction early or late, so keys written together
# do not all expire together.
TTL_JITTER = 0.1


@dataclass(frozen=True)
class CachedUrl:
    external_id: int
    long_url: str


class UrlCache(Protocol):
    def get(self, short_code: str) -> CachedUrl | None:
        """Return the cached URL. A cache failure counts as a miss."""
        ...

    def put(self, short_code: str, url: CachedUrl) -> None:
        """Store the URL. A cache failure is ignored."""
        ...


class RedisUrlCache:
    """Expects a Redis client with socket timeouts set."""

    def __init__(self, client: redis.Redis, ttl_seconds: int) -> None:
        self._client = client
        self._ttl_seconds = ttl_seconds

    def get(self, short_code: str) -> CachedUrl | None:
        try:
            raw = self._client.get(short_code)
            if raw is None:
                return None
            data = json.loads(raw)
            return CachedUrl(external_id=int(data["externalId"]), long_url=str(data["longURL"]))
        except (redis.RedisError, ValueError, KeyError, TypeError) as error:
            logger.warning("Cache read failed for %s: %r", short_code, error)
            return None

    def put(self, short_code: str, url: CachedUrl) -> None:
        value = json.dumps({"externalId": url.external_id, "longURL": url.long_url})
        try:
            self._client.set(short_code, value, ex=self._jittered_ttl())
        except redis.RedisError as error:
            logger.warning("Cache write failed for %s: %r", short_code, error)

    def _jittered_ttl(self) -> int:
        spread = self._ttl_seconds * TTL_JITTER
        return max(1, round(self._ttl_seconds + random.uniform(-spread, spread)))
