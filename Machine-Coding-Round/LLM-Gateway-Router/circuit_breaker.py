from provider import Provider, Outcome, ErrorType, ProviderError
from trip_policy import TripPolicy
from enum import Enum
from typing import Callable, Optional

import logging
import threading
import time

logger = logging.getLogger(__name__)

# Errors caused by the request itself, not by the provider. They never count toward tripping.
IGNORED_ERRORS = {ErrorType.BAD_REQUEST, ErrorType.CONTEXT_SIZE_EXCEEDED}


class RejectReason(Enum):
    OPEN = "OPEN"                    # circuit open, cooldown not over
    NO_PROBE_SLOT = "NO_PROBE_SLOT"  # HALF_OPEN, all probe slots taken
    SHED = "SHED"                    # CLOSED, but this request fell in the shed share


class CircuitOpenError(Exception):
    """The breaker rejected the request without calling the provider."""

    def __init__(self, provider_name: str, reason: RejectReason) -> None:
        super().__init__(f"{provider_name}: request rejected ({reason.value})")
        self.provider_name = provider_name
        self.reason = reason


class CircuitStatus(Enum):
    OPEN = "OPEN"
    CLOSED = "CLOSED"
    HALF_OPEN = "HALF_OPEN"

class CircuitBreaker(Provider):
    """
    Wraps one Provider. Rejects calls while the provider is unhealthy, sheds a share
    of traffic when the trip policy says so, and probes for recovery after a cooldown.

    Concurrency: one lock (`self._lock`) guards breaker state AND the trip policy.
    The lock is never held while the inner provider is called.
    """

    def __init__(
        self,
        provider: Provider,
        trip_policy: TripPolicy,
        clock: Callable[[], float] = time.monotonic,
        cooldown_seconds: float = 5,
        max_probes: int = 5,
    ):
        self.provider = provider
        self.trip_policy = trip_policy
        self._clock = clock
        self.cooldown_seconds = cooldown_seconds
        self.max_probes = max_probes
        self.probes = 0
        self.status = CircuitStatus.CLOSED
        self.shed_percentage = 0
        self._lock = threading.Lock()
        self.cooldown_until = 0

    @property
    def name(self) -> str:
        return self.provider.name

    @property
    def max_context_tokens(self) -> int:
        return self.provider.max_context_tokens

    def parseBody(self, body: dict):
        return self.provider.parseBody(body)

    def parseResponse(self, response: dict):
        return self.provider.parseResponse(response)

    def call(self, request_id: str, body: dict, timeout_s: Optional[float] = None, allow_shed: bool = True) -> Outcome:
        is_probe = self._admit(request_id, allow_shed)

        # No lock held during the provider call.
        try:
            response = self.provider.call(request_id, body, timeout_s)
        except ProviderError as e:
            self._record_outcome(is_probe, e.error_type)
            raise
        except Exception as e:
            # Anything unexpected becomes a ProviderError so the router handles one error type.
            self._record_outcome(is_probe, ErrorType.INTERNAL_SERVER_ERROR)
            raise ProviderError(ErrorType.INTERNAL_SERVER_ERROR, f"{self.name}: {e!r}") from e

        self._record_outcome(is_probe, None)
        return response

    def _admit(self, request_id: str, allow_shed: bool) -> bool:
        """
        Decide whether this request may reach the provider.
        Returns True if the request is a recovery probe, False if it is a normal call.
        Raises CircuitOpenError if the request is rejected.
        """
        # Race prevented: without the lock, two threads could both see "cooldown over"
        # and both switch to HALF_OPEN, or both take the last probe slot.
        with self._lock:
            if self.status == CircuitStatus.OPEN:
                if self._clock() < self.cooldown_until:
                    raise CircuitOpenError(self.name, RejectReason.OPEN)
                self._set_status(CircuitStatus.HALF_OPEN, "cooldown over")
                self.cooldown_until = 0
                self.probes = 0

            if self.status == CircuitStatus.HALF_OPEN:
                if self.probes >= self.max_probes:
                    raise CircuitOpenError(self.name, RejectReason.NO_PROBE_SLOT)
                self.probes += 1
                return True

            if allow_shed and hash(request_id) % 100 < self.shed_percentage:
                raise CircuitOpenError(self.name, RejectReason.SHED)

            return False

    def _record_outcome(self, is_probe: bool, error: Optional[ErrorType]) -> None:
        """error is None for a success."""
        with self._lock:
            if error in IGNORED_ERRORS:
                self._record_ignored(is_probe, error)
            elif is_probe:
                self._record_probe_outcome(error)
            else:
                self._record_call_outcome(error)

    # Callers must hold self._lock.
    def _record_ignored(self, is_probe: bool, error: ErrorType) -> None:
        # The request was at fault, not the provider: say nothing about provider health.
        logger.info("%s: %s ignored for circuit health (request error)", self.name, error.value)
        # A probe that ended in an ignored error tells us nothing. Free its slot, otherwise
        # max_probes bad requests would use up every slot and the breaker could never recover.
        if is_probe and self.status == CircuitStatus.HALF_OPEN and self.probes > 0:
            self.probes -= 1

    # Callers must hold self._lock.
    def _record_probe_outcome(self, error: Optional[ErrorType]) -> None:
        # Another probe already closed or re-opened the circuit; this result is stale.
        if self.status != CircuitStatus.HALF_OPEN:
            return

        if error is None:
            self._close("probe succeeded")
        else:
            self._trip(f"probe failed: {error.value}")

    # Callers must hold self._lock.
    def _record_call_outcome(self, error: Optional[ErrorType]) -> None:
        # A normal call that started before a trip and finished after it must not
        # affect the OPEN/HALF_OPEN circuit.
        if self.status != CircuitStatus.CLOSED:
            return

        # Race prevented: record + threshold check + trip happen under one lock, so
        # concurrent failures can't lose counts or trip the circuit twice.
        if error is None:
            self.trip_policy.record_success()
        else:
            self.trip_policy.record_failure(error)
        shed = self.trip_policy.shed_percent()

        if shed >= 100:
            self._trip(f"error rate over trip threshold (last error: {error.value if error else 'none'})")
        elif shed != self.shed_percentage:
            logger.info("%s: shed %d%% -> %d%%", self.name, self.shed_percentage, shed)
            self.shed_percentage = shed

    # Callers must hold self._lock.
    def _trip(self, reason: str) -> None:
        self._set_status(CircuitStatus.OPEN, reason)
        self.cooldown_until = self._clock() + self.cooldown_seconds
        self.probes = 0
        self.shed_percentage = 0

    # Callers must hold self._lock.
    def _close(self, reason: str) -> None:
        self._set_status(CircuitStatus.CLOSED, reason)
        self.cooldown_until = 0
        self.probes = 0
        self.shed_percentage = 0
        # Drop pre-trip failures so they don't re-trip the circuit right away.
        self.trip_policy.reset()

    # Callers must hold self._lock.
    def _set_status(self, new_status: CircuitStatus, reason: str) -> None:
        logger.warning("%s: %s -> %s (%s)", self.name, self.status.value, new_status.value, reason)
        self.status = new_status
