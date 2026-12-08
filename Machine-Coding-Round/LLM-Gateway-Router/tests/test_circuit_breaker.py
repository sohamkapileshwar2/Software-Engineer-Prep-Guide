import itertools
import logging
import threading

import pytest

from circuit_breaker import IGNORED_ERRORS, CircuitBreaker, CircuitOpenError, CircuitStatus, RejectReason
from fakes import FakeClock
from provider import ErrorType, Outcome, Provider, ProviderError
from trip_policy import RollingWindowConfiguration, RollingWindowPolicy, TripPolicy

COOLDOWN = 5
MAX_PROBES = 3
Threshold = RollingWindowConfiguration.Threshold


# --- Test doubles ------------------------------------------------------------

def success() -> Outcome:
    return Outcome(status=Outcome.Status.SUCCESS, data=Outcome.OutcomeData(message="ok"))


def failure(error_type=ErrorType.TIMEOUT) -> ProviderError:
    return ProviderError(error_type, "scripted failure")


class ScriptedProvider(Provider):
    """
    Returns a fixed result for every call. `result` may be an Outcome, an Exception
    (raised), or a callable returning an Outcome (used to block calls in concurrency tests).
    """

    def __init__(self, result=None, name="scripted") -> None:
        self.name = name
        self.max_context_tokens = 100_000
        self.result = result if result is not None else success()
        self.calls = 0
        self._lock = threading.Lock()

    def call(self, request_id, body, timeout_s=None, allow_shed=True) -> Outcome:
        with self._lock:
            self.calls += 1
            result = self.result
        if isinstance(result, Exception):
            raise result
        if callable(result):
            return result()
        return result

    def parseBody(self, body: dict):
        return body

    def parseResponse(self, response: dict):
        return response


class StubPolicy(TripPolicy):
    """Records what the breaker reports and returns a shed value the test sets."""

    def __init__(self, shed: int = 0) -> None:
        self.shed = shed
        self.successes = 0
        self.failures: list[ErrorType] = []
        self.resets = 0

    def record_success(self) -> bool:
        self.successes += 1
        return True

    def record_failure(self, error_type: ErrorType) -> bool:
        self.failures.append(error_type)
        return True

    def shed_percent(self) -> int:
        return self.shed

    def reset(self) -> None:
        self.resets += 1


def make_breaker(provider=None, policy=None, clock=None):
    return CircuitBreaker(
        provider=provider or ScriptedProvider(),
        trip_policy=policy or StubPolicy(),
        clock=clock or FakeClock(),
        cooldown_seconds=COOLDOWN,
        max_probes=MAX_PROBES,
    )


def trip(breaker, provider, policy):
    """Drive the breaker to OPEN through its public API."""
    provider.result = failure()
    policy.shed = 100
    with pytest.raises(ProviderError):
        breaker.call("trip", {})
    assert breaker.status == CircuitStatus.OPEN


def window_totals(policy):
    """Total requests and failures inside a RollingWindowPolicy's window (reads internal buckets)."""
    now_bucket = int(policy._clock())
    total, failures = 0, 0
    for bucket_number, requests, failed, _ in policy.buckets:
        if 0 <= now_bucket - bucket_number < policy.window_size:
            total += requests
            failures += failed
    return total, failures


def count_shed(breaker, ids):
    shed = 0
    for request_id in ids:
        try:
            breaker.call(request_id, {})
        except CircuitOpenError as e:
            assert e.reason == RejectReason.SHED
            shed += 1
    return shed


# --- CLOSED: recording to the policy -----------------------------------------

def test_success_is_recorded_to_policy():
    policy = StubPolicy()
    breaker = make_breaker(policy=policy)

    response = breaker.call("r1", {})

    assert response.status == Outcome.Status.SUCCESS
    assert policy.successes == 1
    assert policy.failures == []


def test_provider_error_is_recorded_and_reraised_unchanged():
    policy = StubPolicy()
    original = failure(ErrorType.TOO_MANY_REQUESTS)
    breaker = make_breaker(provider=ScriptedProvider(original), policy=policy)

    with pytest.raises(ProviderError) as raised:
        breaker.call("r1", {})

    assert raised.value is original
    assert policy.failures == [ErrorType.TOO_MANY_REQUESTS]


def test_unexpected_exception_becomes_provider_error():
    policy = StubPolicy()
    breaker = make_breaker(provider=ScriptedProvider(RuntimeError("boom")), policy=policy)

    with pytest.raises(ProviderError) as raised:
        breaker.call("r1", {})

    assert raised.value.error_type == ErrorType.INTERNAL_SERVER_ERROR
    assert isinstance(raised.value.__cause__, RuntimeError)
    assert policy.failures == [ErrorType.INTERNAL_SERVER_ERROR]


@pytest.mark.parametrize("error_type", [ErrorType.BAD_REQUEST, ErrorType.CONTEXT_SIZE_EXCEEDED])
def test_request_errors_are_reraised_but_not_recorded(error_type):
    policy = StubPolicy()
    breaker = make_breaker(provider=ScriptedProvider(failure(error_type)), policy=policy)

    with pytest.raises(ProviderError):
        breaker.call("r1", {})

    assert policy.failures == []
    assert policy.successes == 0


def test_many_bad_requests_never_trip_healthy_provider():
    clock = FakeClock()
    policy = RollingWindowPolicy(
        size=10,
        configuration=[RollingWindowConfiguration(error_types=list(ErrorType), thresholds=[Threshold(cutoff=40, shed=100)])],
        clock=clock,
    )
    breaker = make_breaker(provider=ScriptedProvider(failure(ErrorType.BAD_REQUEST)), policy=policy, clock=clock)

    for i in range(100):
        with pytest.raises(ProviderError):
            breaker.call(f"bad-{i}", {})

    assert breaker.status == CircuitStatus.CLOSED
    assert breaker.shed_percentage == 0


def test_ignored_error_during_half_open_frees_probe_slot():
    clock = FakeClock()
    provider, policy = ScriptedProvider(), StubPolicy()
    breaker = make_breaker(provider=provider, policy=policy, clock=clock)
    trip(breaker, provider, policy)
    clock.advance(COOLDOWN)

    # More bad-request probes than there are slots: each one must give its slot back.
    provider.result = failure(ErrorType.BAD_REQUEST)
    for i in range(MAX_PROBES * 2):
        with pytest.raises(ProviderError):
            breaker.call(f"bad-probe-{i}", {})
    assert breaker.status == CircuitStatus.HALF_OPEN

    provider.result = success()
    breaker.call("good-probe", {})
    assert breaker.status == CircuitStatus.CLOSED


def test_exposes_inner_provider_name_and_context():
    provider = ScriptedProvider(name="claude")
    provider.max_context_tokens = 200_000
    breaker = make_breaker(provider=provider)

    assert breaker.name == "claude"
    assert breaker.max_context_tokens == 200_000


# --- CLOSED: shedding and tripping -------------------------------------------

def test_trips_when_policy_returns_100():
    provider, policy = ScriptedProvider(), StubPolicy()
    breaker = make_breaker(provider=provider, policy=policy)

    trip(breaker, provider, policy)

    calls_before = provider.calls
    with pytest.raises(CircuitOpenError) as raised:
        breaker.call("r2", {})
    assert raised.value.reason == RejectReason.OPEN
    assert raised.value.provider_name == "scripted"
    assert provider.calls == calls_before  # provider not called while OPEN


def test_partial_shed_sheds_some_requests():
    breaker = make_breaker(policy=StubPolicy(shed=50))
    breaker.call("warmup", {})  # breaker reads shed=50 after this call
    assert breaker.shed_percentage == 50
    assert breaker.status == CircuitStatus.CLOSED

    shed = count_shed(breaker, [f"req-{i}" for i in range(400)])

    # hash(request_id) is randomised per process, so allow a wide band around 50%.
    assert 120 < shed < 280


def test_ten_percent_shed_tier_sheds_about_ten_percent_of_ids():
    breaker = make_breaker(policy=StubPolicy(shed=10))
    breaker.call("warmup", {})

    shed = count_shed(breaker, [f"req-{i}" for i in range(2000)])

    assert 120 < shed < 280  # ~200 expected


def test_same_request_id_always_gets_same_shed_decision():
    breaker = make_breaker(policy=StubPolicy(shed=50))
    breaker.call("warmup", {})

    for i in range(50):
        request_id = f"req-{i}"
        first = count_shed(breaker, [request_id])
        for _ in range(5):
            assert count_shed(breaker, [request_id]) == first


def test_zero_shed_sheds_nothing():
    breaker = make_breaker(policy=StubPolicy(shed=0))
    assert count_shed(breaker, [f"req-{i}" for i in range(200)]) == 0


def test_allow_shed_false_never_sheds():
    breaker = make_breaker(policy=StubPolicy(shed=99))
    breaker.call("warmup", {})
    assert breaker.shed_percentage == 99

    for i in range(200):
        breaker.call(f"req-{i}", {}, allow_shed=False)


# --- OPEN -> HALF_OPEN -------------------------------------------------------

def test_rejects_until_cooldown_then_allows_probe():
    clock = FakeClock()
    provider, policy = ScriptedProvider(), StubPolicy()
    breaker = make_breaker(provider=provider, policy=policy, clock=clock)
    trip(breaker, provider, policy)
    provider.result = success()

    clock.advance(COOLDOWN - 0.1)
    with pytest.raises(CircuitOpenError):
        breaker.call("early", {})

    clock.advance(0.1)
    response = breaker.call("probe", {})
    assert response.status == Outcome.Status.SUCCESS


def test_probe_success_closes_resets_policy_and_reuses_provider():
    clock = FakeClock()
    provider, policy = ScriptedProvider(), StubPolicy()
    breaker = make_breaker(provider=provider, policy=policy, clock=clock)
    trip(breaker, provider, policy)

    provider.result = success()
    policy.shed = 0
    clock.advance(COOLDOWN)
    breaker.call("probe", {})

    assert breaker.status == CircuitStatus.CLOSED
    assert policy.resets == 1
    assert breaker.shed_percentage == 0

    calls_before = provider.calls
    for i in range(20):
        assert breaker.call(f"after-{i}", {}).status == Outcome.Status.SUCCESS
    assert provider.calls == calls_before + 20


def test_probe_result_not_recorded_to_policy():
    clock = FakeClock()
    provider, policy = ScriptedProvider(), StubPolicy()
    breaker = make_breaker(provider=provider, policy=policy, clock=clock)
    trip(breaker, provider, policy)
    successes_before, failures_before = policy.successes, len(policy.failures)

    provider.result = success()
    clock.advance(COOLDOWN)
    breaker.call("probe", {})

    assert policy.successes == successes_before
    assert len(policy.failures) == failures_before


def test_probe_failure_reopens_with_new_cooldown():
    clock = FakeClock()
    provider, policy = ScriptedProvider(), StubPolicy()
    breaker = make_breaker(provider=provider, policy=policy, clock=clock)
    trip(breaker, provider, policy)

    clock.advance(COOLDOWN)
    with pytest.raises(ProviderError):
        breaker.call("probe", {})  # provider still fails

    assert breaker.status == CircuitStatus.OPEN
    assert breaker.cooldown_until == clock() + COOLDOWN
    assert policy.resets == 0
    with pytest.raises(CircuitOpenError):
        breaker.call("too-soon", {})


def test_probe_exception_reopens():
    clock = FakeClock()
    provider, policy = ScriptedProvider(), StubPolicy()
    breaker = make_breaker(provider=provider, policy=policy, clock=clock)
    trip(breaker, provider, policy)

    provider.result = RuntimeError("still down")
    clock.advance(COOLDOWN)
    with pytest.raises(ProviderError):
        breaker.call("probe", {})

    assert breaker.status == CircuitStatus.OPEN


def test_state_changes_are_logged(caplog):
    clock = FakeClock()
    provider, policy = ScriptedProvider(), StubPolicy()
    breaker = make_breaker(provider=provider, policy=policy, clock=clock)

    with caplog.at_level(logging.INFO, logger="circuit_breaker"):
        trip(breaker, provider, policy)
        provider.result = success()
        policy.shed = 0
        clock.advance(COOLDOWN)
        breaker.call("probe", {})

    messages = [r.getMessage() for r in caplog.records]
    assert any("scripted: CLOSED -> OPEN" in m for m in messages)
    assert any("scripted: OPEN -> HALF_OPEN (cooldown over)" in m for m in messages)
    assert any("scripted: HALF_OPEN -> CLOSED (probe succeeded)" in m for m in messages)


# --- Concurrency -------------------------------------------------------------

THREADS = 8


def run_threads(targets):
    threads = [threading.Thread(target=t) for t in targets]
    for t in threads:
        t.start()
    for t in threads:
        t.join()


def call_ignoring_errors(breaker, request_id):
    try:
        breaker.call(request_id, {})
    except (ProviderError, CircuitOpenError):
        pass


def test_concurrent_probes_never_exceed_max_probes():
    clock = FakeClock()
    provider, policy = ScriptedProvider(), StubPolicy()
    breaker = make_breaker(provider=provider, policy=policy, clock=clock)
    trip(breaker, provider, policy)
    clock.advance(COOLDOWN)

    release = threading.Event()
    provider.result = lambda: (release.wait(timeout=5), success())[1]  # probes block in flight
    rejected = []
    lock = threading.Lock()

    def attempt(i):
        try:
            breaker.call(f"probe-{i}", {})
        except CircuitOpenError as e:
            assert e.reason == RejectReason.NO_PROBE_SLOT
            with lock:
                rejected.append(i)

    threads = [threading.Thread(target=attempt, args=(i,)) for i in range(20)]
    for t in threads:
        t.start()
    # Wait until every thread has either been rejected or is blocked inside the provider.
    for _ in range(500):
        with lock:
            settled = len(rejected) + breaker.probes == 20
        if settled:
            break
        threading.Event().wait(0.01)
    release.set()
    for t in threads:
        t.join()

    assert len(rejected) == 20 - MAX_PROBES
    assert breaker.status == CircuitStatus.CLOSED


def test_late_result_from_before_trip_is_ignored():
    clock = FakeClock()
    policy = StubPolicy()
    provider = ScriptedProvider()
    breaker = make_breaker(provider=provider, policy=policy, clock=clock)

    entered, release = threading.Event(), threading.Event()

    def slow_success():
        entered.set()
        release.wait(timeout=5)
        return success()

    provider.result = slow_success
    slow = threading.Thread(target=breaker.call, args=("slow", {}))
    slow.start()
    entered.wait(timeout=5)  # slow call admitted while CLOSED, now in flight

    trip(breaker, provider, policy)  # another call trips the circuit
    successes_before = policy.successes

    release.set()
    slow.join()

    assert breaker.status == CircuitStatus.OPEN
    assert policy.successes == successes_before


@pytest.mark.usefixtures("frequent_thread_switches")
def test_concurrent_failures_trip_exactly_once(caplog):
    # Race prevented: two threads both seeing "shed 100" and both tripping.
    clock = FakeClock()
    policy = RollingWindowPolicy(
        size=10,
        configuration=[RollingWindowConfiguration(error_types=list(ErrorType), thresholds=[Threshold(cutoff=40, shed=100)])],
        clock=clock,
    )
    breaker = make_breaker(provider=ScriptedProvider(failure()), policy=policy, clock=clock)

    def worker():
        for i in range(500):
            call_ignoring_errors(breaker, f"r-{i}")

    with caplog.at_level(logging.WARNING, logger="circuit_breaker"):
        run_threads([worker] * THREADS)

    trips = [r for r in caplog.records if "CLOSED -> OPEN" in r.getMessage()]
    assert breaker.status == CircuitStatus.OPEN
    assert len(trips) == 1


@pytest.mark.usefixtures("frequent_thread_switches")
def test_concurrent_calls_lose_no_counts():
    # Race prevented: lost increments in the policy's buckets, and iterating a bucket's
    # error dict while another thread adds a key. No thresholds, so it never trips.
    clock = FakeClock()
    policy = RollingWindowPolicy(size=10, clock=clock)
    counter = itertools.count()
    error_types = [e for e in ErrorType if e not in IGNORED_ERRORS]  # only errors the policy records

    def alternate():
        n = next(counter)
        if n % 2:
            raise failure(error_types[n % len(error_types)])
        return success()

    breaker = make_breaker(provider=ScriptedProvider(alternate), policy=policy, clock=clock)
    calls_per_thread = 3000

    def worker():
        for i in range(calls_per_thread):
            call_ignoring_errors(breaker, f"r-{i}")

    run_threads([worker] * THREADS)

    expected = THREADS * calls_per_thread
    assert window_totals(policy) == (expected, expected // 2)


@pytest.mark.usefixtures("frequent_thread_switches")
def test_concurrent_calls_across_second_boundaries_keep_all_counts():
    # Race prevented: a slot being reset for a new second while another thread increments it.
    # Window larger than total elapsed fake time, so nothing expires. Kept small because
    # shed_percent() scans every bucket on each call.
    window = 1_000
    clock = FakeClock()
    policy = RollingWindowPolicy(size=window, clock=clock)
    breaker = make_breaker(policy=policy, clock=clock)
    stop = threading.Event()
    calls_per_thread = 1000

    def ticker():
        # Paced so second boundaries keep rolling over for the whole run.
        for _ in range(window - 1):
            if stop.wait(0.0005):
                return
            clock.advance(1)

    def worker():
        for i in range(calls_per_thread):
            breaker.call(f"r-{i}", {})

    tick_thread = threading.Thread(target=ticker)
    tick_thread.start()
    run_threads([worker] * THREADS)
    stop.set()
    tick_thread.join()

    assert window_totals(policy) == (THREADS * calls_per_thread, 0)


# --- Integration with the real RollingWindowPolicy ---------------------------

def test_real_policy_trip_recover_and_reuse():
    clock = FakeClock()
    policy = RollingWindowPolicy(
        size=10,
        configuration=[RollingWindowConfiguration(
            error_types=list(ErrorType),
            thresholds=[Threshold(cutoff=40, shed=100)],
        )],
        clock=clock,
    )
    provider = ScriptedProvider(failure())
    breaker = make_breaker(provider=provider, policy=policy, clock=clock)

    # 10 failures in one second: 100% errors once min_requests is reached -> trip.
    for i in range(policy.min_requests):
        with pytest.raises(ProviderError):
            breaker.call(f"fail-{i}", {})
    assert breaker.status == CircuitStatus.OPEN

    # Cooldown (5s) is shorter than the window (10s): old failures are still in the window.
    provider.result = success()
    clock.advance(COOLDOWN)
    breaker.call("probe", {})
    assert breaker.status == CircuitStatus.CLOSED

    # Without policy.reset() the old failures would re-trip the circuit here.
    for i in range(50):
        assert breaker.call(f"ok-{i}", {}).status == Outcome.Status.SUCCESS
    assert breaker.status == CircuitStatus.CLOSED
