import pytest

from circuit_breaker import CircuitBreaker, CircuitStatus
from fakes import FakeClock
from llm_router import AllProvidersFailedError, LLMRouter
from provider import ErrorType, FakeProvider, Outcome, ProviderError
from trip_policy import RollingWindowConfiguration, RollingWindowPolicy

COOLDOWN = 5
Threshold = RollingWindowConfiguration.Threshold
OK = None  # FakeProvider script item for a success


def make_policy(clock):
    return RollingWindowPolicy(
        size=10,
        configuration=[RollingWindowConfiguration(error_types=list(ErrorType), thresholds=[Threshold(cutoff=40, shed=100)])],
        clock=clock,
    )


def wrap(provider, clock, policy=None):
    return CircuitBreaker(
        provider=provider,
        trip_policy=policy or make_policy(clock),
        clock=clock,
        cooldown_seconds=COOLDOWN,
        max_probes=3,
    )


@pytest.fixture
def clock():
    return FakeClock()


def make_providers(claude_script=(OK,), openai_script=(OK,), gemini_script=(OK,)):
    return (
        FakeProvider("claude", list(claude_script), max_context_tokens=200_000),
        FakeProvider("openai", list(openai_script), max_context_tokens=128_000),
        FakeProvider("gemini", list(gemini_script), max_context_tokens=1_000_000),
    )


def served_by(response: Outcome) -> str:
    return response.data.provider_name


# --- Routing -----------------------------------------------------------------

def test_healthy_claude_serves_everything(clock):
    claude, openai, gemini = make_providers()
    router = LLMRouter([wrap(claude, clock), wrap(openai, clock), wrap(gemini, clock)])

    for i in range(20):
        assert served_by(router.call(f"r-{i}", {})) == "claude"

    assert openai.calls == 0 and gemini.calls == 0


def test_provider_error_fails_over_to_next_provider(clock):
    claude, openai, gemini = make_providers(claude_script=[ErrorType.OUTAGE])
    router = LLMRouter([wrap(claude, clock), wrap(openai, clock), wrap(gemini, clock)])

    assert served_by(router.call("r-1", {})) == "openai"
    assert claude.calls == 1


def test_tripped_claude_is_skipped_without_being_called(clock):
    claude, openai, gemini = make_providers(claude_script=[ErrorType.OUTAGE])
    claude_breaker = wrap(claude, clock)
    router = LLMRouter([claude_breaker, wrap(openai, clock), wrap(gemini, clock)])

    for i in range(10):  # min_requests failures -> trip
        router.call(f"fail-{i}", {})
    assert claude_breaker.status == CircuitStatus.OPEN
    calls_at_trip = claude.calls

    for i in range(20):
        assert served_by(router.call(f"r-{i}", {})) == "openai"
    assert claude.calls == calls_at_trip


def test_traffic_returns_to_claude_after_recovery(clock):
    claude, openai, gemini = make_providers(claude_script=[ErrorType.OUTAGE])
    claude_breaker = wrap(claude, clock)
    router = LLMRouter([claude_breaker, wrap(openai, clock), wrap(gemini, clock)])
    for i in range(10):
        router.call(f"fail-{i}", {})
    assert claude_breaker.status == CircuitStatus.OPEN

    claude.set_script([OK])
    clock.advance(COOLDOWN)

    assert served_by(router.call("probe", {})) == "claude"
    assert claude_breaker.status == CircuitStatus.CLOSED
    for i in range(20):
        assert served_by(router.call(f"r-{i}", {})) == "claude"


def test_router_works_with_plain_providers():
    claude, openai, gemini = make_providers(claude_script=[ErrorType.TIMEOUT])
    router = LLMRouter([claude, openai, gemini])  # no breakers

    assert served_by(router.call("r-1", {})) == "openai"


# --- Error rules -------------------------------------------------------------

def test_bad_request_is_raised_immediately_without_cascading(clock):
    claude, openai, gemini = make_providers(claude_script=[ErrorType.BAD_REQUEST])
    router = LLMRouter([wrap(claude, clock), wrap(openai, clock), wrap(gemini, clock)])

    with pytest.raises(ProviderError) as raised:
        router.call("r-1", {})

    assert raised.value.error_type == ErrorType.BAD_REQUEST
    assert openai.calls == 0 and gemini.calls == 0


def test_context_too_long_skips_smaller_windows(clock):
    # claude 200k fails -> openai 128k is smaller, skipped -> gemini 1M serves it.
    claude, openai, gemini = make_providers(claude_script=[ErrorType.CONTEXT_SIZE_EXCEEDED])
    router = LLMRouter([wrap(claude, clock), wrap(openai, clock), wrap(gemini, clock)])

    assert served_by(router.call("r-1", {})) == "gemini"
    assert openai.calls == 0


def test_context_too_long_raised_when_no_bigger_window(clock):
    claude = FakeProvider("claude", [ErrorType.CONTEXT_SIZE_EXCEEDED], max_context_tokens=200_000)
    openai = FakeProvider("openai", [OK], max_context_tokens=128_000)
    router = LLMRouter([wrap(claude, clock), wrap(openai, clock)])

    with pytest.raises(ProviderError) as raised:
        router.call("r-1", {})

    assert raised.value.error_type == ErrorType.CONTEXT_SIZE_EXCEEDED
    assert openai.calls == 0


# --- Everything fails --------------------------------------------------------

def test_all_providers_failed_lists_each_reason(clock):
    claude, openai, gemini = make_providers(
        claude_script=[ErrorType.OUTAGE],
        openai_script=[ErrorType.TOO_MANY_REQUESTS],
        gemini_script=[ErrorType.TIMEOUT],
    )
    router = LLMRouter([wrap(claude, clock), wrap(openai, clock), wrap(gemini, clock)])

    with pytest.raises(AllProvidersFailedError) as raised:
        router.call("r-1", {})

    assert raised.value.attempts == [
        ("claude", ErrorType.OUTAGE.value),
        ("openai", ErrorType.TOO_MANY_REQUESTS.value),
        ("gemini", ErrorType.TIMEOUT.value),
    ]


def test_all_breakers_open_fails_fast_with_zero_calls(clock):
    claude, openai, gemini = make_providers(
        claude_script=[ErrorType.OUTAGE], openai_script=[ErrorType.OUTAGE], gemini_script=[ErrorType.OUTAGE],
    )
    breakers = [wrap(claude, clock), wrap(openai, clock), wrap(gemini, clock)]
    router = LLMRouter(breakers)
    for i in range(10):
        with pytest.raises(AllProvidersFailedError):
            router.call(f"fail-{i}", {})
    assert all(b.status == CircuitStatus.OPEN for b in breakers)
    calls_before = (claude.calls, openai.calls, gemini.calls)

    with pytest.raises(AllProvidersFailedError) as raised:
        router.call("r-1", {})

    assert (claude.calls, openai.calls, gemini.calls) == calls_before
    assert raised.value.attempts == [("claude", "OPEN"), ("openai", "OPEN"), ("gemini", "OPEN")]


# --- Shedding ----------------------------------------------------------------

class FixedShedPolicy(RollingWindowPolicy):
    """Real policy whose shed value is pinned, so shedding is easy to set up."""

    def __init__(self, shed, clock):
        super().__init__(size=10, clock=clock)
        self.shed = shed

    def shed_percent(self) -> int:
        return self.shed


def test_shed_traffic_goes_to_next_provider(clock):
    claude, openai, gemini = make_providers()
    claude_breaker = wrap(claude, clock, policy=FixedShedPolicy(50, clock))
    router = LLMRouter([claude_breaker, wrap(openai, clock), wrap(gemini, clock)])
    router.call("warmup", {})  # breaker picks up shed=50

    served = [served_by(router.call(f"r-{i}", {})) for i in range(400)]

    assert 120 < served.count("openai") < 280
    assert served.count("claude") + served.count("openai") == 400


def test_last_provider_never_sheds(clock):
    claude, openai, gemini = make_providers(claude_script=[ErrorType.OUTAGE])
    gemini_breaker = wrap(gemini, clock, policy=FixedShedPolicy(99, clock))
    router = LLMRouter([wrap(claude, clock, policy=FixedShedPolicy(0, clock)), gemini_breaker])
    router.call("warmup", {})
    assert gemini_breaker.shed_percentage == 99

    for i in range(200):
        assert served_by(router.call(f"r-{i}", {})) == "gemini"
