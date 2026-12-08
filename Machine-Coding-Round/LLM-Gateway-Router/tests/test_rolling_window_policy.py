from fakes import FakeClock
from provider import ErrorType
from trip_policy import RollingWindowConfiguration, RollingWindowPolicy

Threshold = RollingWindowConfiguration.Threshold
ALL_ERRORS = list(ErrorType)


def make_policy(clock, size=10, configuration=None):
    return RollingWindowPolicy(size=size, configuration=configuration, clock=clock)


def window_totals(policy):
    """Total requests and failures currently inside the window (reads internal buckets)."""
    now_bucket = int(policy._clock())
    total, failures = 0, 0
    for bucket_number, requests, failed, _ in policy.buckets:
        if 0 <= now_bucket - bucket_number < policy.window_size:
            total += requests
            failures += failed
    return total, failures


def record(policy, successes=0, failures=0, error_type=ErrorType.TIMEOUT):
    for _ in range(successes):
        policy.record_success()
    for _ in range(failures):
        policy.record_failure(error_type)


# --- Bucketing ---------------------------------------------------------------

def test_calls_in_same_second_share_a_bucket():
    clock = FakeClock(start=1000.1)
    policy = make_policy(clock)

    record(policy, successes=2)
    clock.advance(0.8)  # 1000.9, same second
    record(policy, failures=1)

    used = [b for b in policy.buckets if b[0] != -1]
    assert len(used) == 1
    assert used[0][:3] == (1000, 3, 1)


def test_counts_aggregate_across_buckets_within_window():
    clock = FakeClock()
    policy = make_policy(clock, size=10)

    for _ in range(5):
        record(policy, successes=1, failures=1)
        clock.advance(1)

    clock.advance(-1)  # back to last bucket written; all 5 seconds still in window
    assert window_totals(policy) == (10, 5)


def test_bucket_expires_after_window_size_seconds():
    clock = FakeClock()
    policy = make_policy(clock, size=10)
    record(policy, failures=20)

    clock.advance(9)
    assert window_totals(policy) == (20, 20)

    clock.advance(1)  # exactly `size` seconds later
    assert window_totals(policy) == (0, 0)


def test_partial_expiry_keeps_newer_buckets():
    clock = FakeClock()
    policy = make_policy(clock, size=10)
    record(policy, failures=4)          # t=1000
    clock.advance(5)
    record(policy, successes=6)         # t=1005

    clock.advance(5)                    # t=1010: first bucket out, second in
    assert window_totals(policy) == (6, 0)


def test_slot_reuse_resets_old_counts():
    clock = FakeClock()
    policy = make_policy(clock, size=10)
    record(policy, failures=7)          # bucket 1000 -> slot 0

    clock.advance(10)
    record(policy, successes=1)         # bucket 1010 -> slot 0 again

    slot = policy.buckets[1010 % 10]
    assert slot[:3] == (1010, 1, 0)
    assert slot[3] == {}


# --- Shed evaluation ---------------------------------------------------------

def test_no_configuration_never_sheds():
    clock = FakeClock()
    policy = make_policy(clock)  # configuration=None
    record(policy, failures=50)

    assert policy.shed_percent() == 0


def test_below_min_requests_does_not_shed():
    clock = FakeClock()
    config = [RollingWindowConfiguration(error_types=ALL_ERRORS, thresholds=[Threshold(cutoff=10, shed=100)])]
    policy = make_policy(clock, configuration=config)
    record(policy, failures=policy.min_requests - 1)

    assert policy.shed_percent() == 0


def test_empty_window_does_not_shed():
    clock = FakeClock()
    config = [RollingWindowConfiguration(error_types=ALL_ERRORS, thresholds=[Threshold(cutoff=0, shed=100)])]
    policy = make_policy(clock, configuration=config)

    assert policy.shed_percent() == 0


def test_sheds_when_error_rate_above_cutoff():
    clock = FakeClock()
    config = [RollingWindowConfiguration(error_types=ALL_ERRORS, thresholds=[Threshold(cutoff=50, shed=40)])]
    policy = make_policy(clock, configuration=config)
    record(policy, successes=4, failures=6)  # 60%

    assert policy.shed_percent() == 40


def test_rate_equal_to_cutoff_does_not_shed():
    clock = FakeClock()
    config = [RollingWindowConfiguration(error_types=ALL_ERRORS, thresholds=[Threshold(cutoff=50, shed=40)])]
    policy = make_policy(clock, configuration=config)
    record(policy, successes=5, failures=5)  # exactly 50%

    assert policy.shed_percent() == 0


def test_only_configured_error_types_count():
    clock = FakeClock()
    config = [RollingWindowConfiguration(
        error_types=[ErrorType.TOO_MANY_REQUESTS],
        thresholds=[Threshold(cutoff=30, shed=80)],
    )]
    policy = make_policy(clock, configuration=config)
    record(policy, successes=4, failures=6, error_type=ErrorType.TIMEOUT)  # 60% errors, none are 429

    assert policy.shed_percent() == 0

    record(policy, failures=10, error_type=ErrorType.TOO_MANY_REQUESTS)  # 10/20 = 50% are 429
    assert policy.shed_percent() == 80


def test_thresholds_evaluated_top_to_bottom():
    clock = FakeClock()
    config = [RollingWindowConfiguration(
        error_types=ALL_ERRORS,
        thresholds=[Threshold(cutoff=75, shed=100), Threshold(cutoff=25, shed=50)],
    )]
    policy = make_policy(clock, configuration=config)
    record(policy, successes=6, failures=4)  # 40%: skips 75, matches 25

    assert policy.shed_percent() == 50


def test_rules_evaluated_top_to_bottom_first_match_wins():
    clock = FakeClock()
    config = [
        RollingWindowConfiguration(error_types=[ErrorType.TIMEOUT], thresholds=[Threshold(cutoff=10, shed=20)]),
        RollingWindowConfiguration(error_types=ALL_ERRORS, thresholds=[Threshold(cutoff=10, shed=90)]),
    ]
    policy = make_policy(clock, configuration=config)
    record(policy, successes=5, failures=5, error_type=ErrorType.TIMEOUT)

    assert policy.shed_percent() == 20


def test_reset_clears_window():
    clock = FakeClock()
    config = [RollingWindowConfiguration(error_types=ALL_ERRORS, thresholds=[Threshold(cutoff=50, shed=100)])]
    policy = make_policy(clock, configuration=config)
    record(policy, failures=20)
    assert policy.shed_percent() == 100

    policy.reset()

    assert window_totals(policy) == (0, 0)
    assert policy.shed_percent() == 0


def test_shed_stops_once_failures_leave_window():
    clock = FakeClock()
    config = [RollingWindowConfiguration(error_types=ALL_ERRORS, thresholds=[Threshold(cutoff=50, shed=100)])]
    policy = make_policy(clock, size=10, configuration=config)
    record(policy, failures=10)
    assert policy.shed_percent() == 100

    clock.advance(10)
    assert policy.shed_percent() == 0


# Concurrency: the policy is intentionally not thread-safe; the owning CircuitBreaker
# serialises all access. Concurrency tests live in tests/test_circuit_breaker.py.
