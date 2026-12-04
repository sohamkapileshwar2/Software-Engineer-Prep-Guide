"""Stubs and builders for unit tests."""

import threading
import time
from collections.abc import Sequence

from app.services.key_buffer import KeyBuffer


class StubKeyRepository:
    """Hands out prepared batches in order, then empty batches or `error`."""

    def __init__(
        self,
        batches: Sequence[list[str]] = (),
        error: Exception | None = None,
        claim_seconds: float = 0,
    ) -> None:
        self._batches = list(batches)
        self._claim_seconds = claim_seconds
        self._lock = threading.Lock()
        self.error = error
        self.claimed_sizes: list[int] = []
        self.stored: set[str] = set()

    def claim_batch(self, size: int) -> list[str]:
        time.sleep(self._claim_seconds)
        with self._lock:
            self.claimed_sizes.append(size)
            if self._batches:
                return self._batches.pop(0)
        if self.error:
            raise self.error
        return []

    def add_keys(self, keys: Sequence[str]) -> int:
        added = set(keys) - self.stored
        self.stored |= added
        return len(added)


class FakeMonotonic:
    def __init__(self) -> None:
        self.seconds = 1000.0

    def __call__(self) -> float:
        return self.seconds


def make_keys(count: int, start: int = 0) -> list[str]:
    return [f"{number:07d}" for number in range(start, start + count)]


def make_key_buffer(
    *batches: list[str],
    error: Exception | None = None,
    claim_seconds: float = 0,
    batch_size: int = 500,
    low_watermark: int = 0,
    monotonic: FakeMonotonic | None = None,
) -> tuple[KeyBuffer, StubKeyRepository]:
    repository = StubKeyRepository(batches, error, claim_seconds)
    buffer = KeyBuffer(
        repository,
        batch_size=batch_size,
        low_watermark=low_watermark,
        monotonic=monotonic or FakeMonotonic(),
    )
    return buffer, repository
