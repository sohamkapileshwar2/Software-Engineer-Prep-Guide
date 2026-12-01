"""Snowflake IDs: 41 bits of timestamp, 10 bits of node ID and 12 bits of sequence."""

import threading
import time
from collections.abc import Callable
from datetime import datetime, timezone
from typing import Protocol

from snowflake import SnowflakeGenerator

# IDs count milliseconds from here. Changing it later can repeat IDs.
EPOCH_MILLISECONDS = int(datetime(2026, 1, 1, tzinfo=timezone.utc).timestamp() * 1000)
RETRY_SECONDS = 0.001


class IdGenerator(Protocol):
    def next_id(self) -> int: ...


class SnowflakeIdGenerator:
    def __init__(self, node_id: int, sleep: Callable[[float], None] = time.sleep) -> None:
        self._generator = SnowflakeGenerator(node_id, epoch=EPOCH_MILLISECONDS)
        self._sleep = sleep
        self._lock = threading.Lock()  # The library is not thread safe.

    def next_id(self) -> int:
        with self._lock:
            # No ID means the sequence ran out for this millisecond, or the
            # clock moved backwards. Both pass with time.
            while (new_id := next(self._generator)) is None:
                self._sleep(RETRY_SECONDS)
            return new_id
