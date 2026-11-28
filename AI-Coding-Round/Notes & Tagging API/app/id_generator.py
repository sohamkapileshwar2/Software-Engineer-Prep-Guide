import threading
import time
from typing import Protocol

from snowflake import SnowflakeGenerator

# 2026-01-01T00:00:00Z. Changing this can produce IDs that were already issued.
SNOWFLAKE_EPOCH_MS = 1_767_225_600_000


class IdGenerator(Protocol):
    def new_id(self) -> str: ...


class SnowflakeIdGenerator:
    """Thread-safe Snowflake IDs. Each running process needs its own worker_id."""

    def __init__(self, worker_id: int) -> None:
        self._generator = SnowflakeGenerator(worker_id, epoch=SNOWFLAKE_EPOCH_MS)
        # The library does no locking of its own.
        self._lock = threading.Lock()

    def new_id(self) -> str:
        with self._lock:
            # The library returns None when the current millisecond has no IDs
            # left, or when the clock has moved backwards. Wait until it can
            # issue one.
            while (value := next(self._generator)) is None:
                time.sleep(0.001)
            return str(value)
