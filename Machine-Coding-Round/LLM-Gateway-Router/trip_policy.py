from abc import ABC, abstractmethod
from collections import deque

import time
from typing import Callable, Optional
from dataclasses import dataclass

from provider import ErrorType

class TripPolicy(ABC):
    """
    NOT thread-safe on purpose. A policy is owned by exactly one CircuitBreaker and is
    only ever called while that breaker's lock is held. One lock guards breaker state
    and policy together, so "record a failure, then check the threshold" is atomic.
    """

    @abstractmethod
    def record_failure(self, error_type: ErrorType) -> bool:
        pass

    @abstractmethod
    def record_success(self) -> bool:
        pass

    @abstractmethod
    def shed_percent(self) -> int:
        pass

    @abstractmethod
    def reset(self) -> None:
        """Forget all recorded outcomes. Called when the circuit closes after recovery."""
        pass

@dataclass
class RollingWindowConfiguration:

    @dataclass
    class Threshold:
        cutoff: int
        shed: int

    error_types: list[ErrorType]
    thresholds: list[Threshold]

class RollingWindowPolicy(TripPolicy):

    def __init__(
        self,
        size: int = 10,
        configuration: Optional[list[RollingWindowConfiguration]] = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        # Each bucket covers 1 second, so the window spans `size` seconds.
        self.window_size = size
        self.configuration = configuration or []
        self.buckets = self._empty_buckets()
        self._clock = clock
        self.min_requests = 10

    def _empty_buckets(self) -> list:
        return [(-1, -1, -1, {}) for _ in range(self.window_size)] # (bucket_num, total_requests, failures, error counts)

    def reset(self) -> None:
        self.buckets = self._empty_buckets()

    def record_success(self) -> bool:
        bucket_number = int(self._clock())  # 1-second buckets
        slot = bucket_number % self.window_size

        if self.buckets[slot][0] != bucket_number:
            self.buckets[slot] = (bucket_number, 1, 0, {})
        else:
            self.buckets[slot] = (bucket_number, self.buckets[slot][1] + 1, self.buckets[slot][2], self.buckets[slot][3])

        return True

    
    def record_failure(self, error_type: ErrorType) -> bool:
        bucket_number = int(self._clock())  # 1-second buckets
        slot = bucket_number % self.window_size

        if self.buckets[slot][0] != bucket_number:
            self.buckets[slot] = (bucket_number, 1, 1, {error_type.value: 1})
        else:
            error_counts = self.buckets[slot][3]
            error_counts[error_type.value] = error_counts.get(error_type.value, 0) + 1
            self.buckets[slot] = (bucket_number, self.buckets[slot][1] + 1, self.buckets[slot][2] + 1, error_counts)

        return True

    def shed_percent(self) -> int:

        bucket_num = int(self._clock())

        total_reqs = 0
        errors = {}

        for bucket in self.buckets:
            # Only buckets from the last `size` seconds; unused slots (-1) are far in the past.
            if 0 <= bucket_num - bucket[0] < self.window_size:
                total_reqs += bucket[1]
                for error, count in bucket[3].items():
                    errors[error] = errors.get(error, 0) + count

        if total_reqs < self.min_requests:
            return 0

        for rule in self.configuration:
            thresholds = rule.thresholds
            threshold_error_types = rule.error_types

            total_failures = 0
            for error in threshold_error_types:
                total_failures += errors.get(error.value, 0)

            for threshold in thresholds:
                if (total_failures / total_reqs) * 100 > threshold.cutoff:
                    return threshold.shed

        return 0


    