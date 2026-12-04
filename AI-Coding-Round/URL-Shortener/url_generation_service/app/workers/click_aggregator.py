import logging
import time
from collections.abc import Callable

from app.domain.click_event import MalformedClickEvent, decode_click
from app.repositories.interfaces import ClickRepository

logger = logging.getLogger("click_worker")

MAX_ATTEMPTS = 3
RETRY_DELAY_SECONDS = 0.5


class FlushFailed(Exception):
    """Some increments are still failing. Nothing may be committed yet."""


class ClickAggregator:
    """Sums clicks per URL over a batch of messages, then writes the sums.

    The batch is flushed when it holds `max_messages` messages or its first
    message is `flush_seconds` old. Not thread safe: each worker has its own.
    """

    def __init__(
        self,
        repository: ClickRepository,
        max_messages: int,
        flush_seconds: float,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._repository = repository
        self._max_messages = max_messages
        self._flush_seconds = flush_seconds
        self._clock = clock
        self._sleep = sleep
        self._messages = 0
        self._started_at = 0.0
        self._deltas: dict[int, int] = {}

    @property
    def message_count(self) -> int:
        return self._messages

    def add(self, raw: bytes | None) -> None:
        """Count one message. A malformed one is logged and skipped."""
        if self._messages == 0:
            self._started_at = self._clock()
        self._messages += 1
        try:
            url_id = decode_click(raw)
        except MalformedClickEvent as error:
            logger.warning("Skipped a malformed message %r: %s", raw, error)
            return
        self._deltas[url_id] = self._deltas.get(url_id, 0) + 1

    def should_flush(self) -> bool:
        if self._messages == 0:
            return False
        return (
            self._messages >= self._max_messages
            or self._clock() - self._started_at >= self._flush_seconds
        )

    def flush(self) -> None:
        """Write the sums. Raises FlushFailed, and a later call continues with the failures only."""
        for attempt in range(1, MAX_ATTEMPTS + 1):
            self._write_remaining()
            if not self._deltas:
                break
            if attempt < MAX_ATTEMPTS:
                self._sleep(RETRY_DELAY_SECONDS)
        if self._deltas:
            raise FlushFailed(f"{len(self._deltas)} increments failed")
        self.reset()

    def reset(self) -> None:
        """Forget the batch, for example when its partitions are taken away."""
        self._messages = 0
        self._deltas = {}

    def _write_remaining(self) -> None:
        for url_id, delta in list(self._deltas.items()):
            try:
                self._repository.add_clicks(url_id, delta)
            except Exception as error:
                logger.warning("Increment for URL %s failed: %r", url_id, error)
            else:
                del self._deltas[url_id]
