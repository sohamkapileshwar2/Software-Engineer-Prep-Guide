import logging
import threading
import time
from collections import deque
from collections.abc import Callable

from app.errors import KeyStoreUnavailable, NoKeyAvailable
from app.repositories.interfaces import KeyRepository

logger = logging.getLogger(__name__)

BATCH_SIZE = 500
# A new batch is claimed when this many keys or fewer are left.
LOW_WATERMARK = 50
# After a failed claim, requests do not try the store again for this long.
RETRY_AFTER_FAILURE_SECONDS = 5.0


class KeyBuffer:
    """Holds claimed keys in memory and hands out each one once."""

    def __init__(
        self,
        repository: KeyRepository,
        batch_size: int = BATCH_SIZE,
        low_watermark: int = LOW_WATERMARK,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        self._repository = repository
        self._batch_size = batch_size
        self._low_watermark = low_watermark
        self._monotonic = monotonic
        self._keys: deque[str] = deque()
        self._retry_at = 0.0
        self._lock = threading.Lock()

    def next_key(self) -> str:
        with self._lock:
            if len(self._keys) <= self._low_watermark:
                self._refill()
            if not self._keys:
                raise NoKeyAvailable
            return self._keys.popleft()

    def _refill(self) -> None:
        if self._monotonic() < self._retry_at:
            return
        try:
            self._keys.extend(self._repository.claim_batch(self._batch_size))
        except KeyStoreUnavailable:
            self._retry_at = self._monotonic() + RETRY_AFTER_FAILURE_SECONDS
            logger.exception("Could not claim keys, %d still held", len(self._keys))
