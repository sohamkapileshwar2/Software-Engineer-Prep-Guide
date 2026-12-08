"""
Scripted walkthrough of the LLM router. Run with:  python3 main.py

Each phase scripts how the providers behave, sends some requests, and the logs show
what the router and circuit breakers do. Total run time is about 5 seconds (one real
cooldown wait and one wait for the error window to clear). The random SimulatedProvider classes in provider.py are not used here,
because random failures make the walkthrough hard to follow.
"""

from llm_router import LLMRouter, AllProvidersFailedError
from provider import Provider, FakeProvider, ErrorType, ProviderError
from circuit_breaker import CircuitBreaker, CircuitStatus
from trip_policy import RollingWindowPolicy, RollingWindowConfiguration

import logging
import time

COOLDOWN_SECONDS = 2
POLICY_WINDOW_SECONDS = 3  # short so the demo doesn't have to wait long for old results to expire
MAX_PROBES = 3
OK = None  # FakeProvider script item for a success

logger = logging.getLogger("demo")


def make_trip_policy() -> RollingWindowPolicy:
    # From Design.MD: >5% errors => shed 10%, >25% => shed 70%, >40% => shed all (trip).
    # Thresholds are checked top to bottom, so list the highest cutoff first.
    Threshold = RollingWindowConfiguration.Threshold
    all_errors = RollingWindowConfiguration(
        error_types=list(ErrorType),
        thresholds=[
            Threshold(cutoff=40, shed=100),
            Threshold(cutoff=25, shed=70),
            Threshold(cutoff=5, shed=10),
        ],
    )
    return RollingWindowPolicy(size=POLICY_WINDOW_SECONDS, configuration=[all_errors])


def wrap(provider: Provider) -> CircuitBreaker:
    # Each breaker needs its own policy: the policy holds that provider's error window.
    return CircuitBreaker(
        provider=provider,
        trip_policy=make_trip_policy(),
        cooldown_seconds=COOLDOWN_SECONDS,
        max_probes=MAX_PROBES,
    )


def phase(title: str) -> None:
    logger.info("")
    logger.info("=" * 70)
    logger.info(title)
    logger.info("=" * 70)


def send(router: LLMRouter, request_id: str, body: dict) -> None:
    # The router and breakers log what happened; failures are expected in this demo.
    try:
        router.call(request_id=request_id, body=body)
    except (AllProvidersFailedError, ProviderError):
        pass


def send_many(router: LLMRouter, prefix: str, count: int, body: dict) -> None:
    for i in range(count):
        send(router, f"{prefix}-{i}", body)


def send_until(router: LLMRouter, prefix: str, body: dict, done, limit: int = 100) -> None:
    """Send requests until done() is true (or `limit` requests), then report how many it took."""
    for i in range(limit):
        if done():
            logger.info("took %d requests", i)
            return
        send(router, f"{prefix}-{i}", body)
    logger.info("stopped after %d requests", limit)


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s.%(msecs)03d %(levelname)-7s %(name)-15s %(message)s",
        datefmt="%H:%M:%S",
    )

    anthropic = FakeProvider("anthropic", [OK], max_context_tokens=200_000)
    openai = FakeProvider("openai", [OK], max_context_tokens=128_000)
    gemini = FakeProvider("gemini", [OK], max_context_tokens=1_000_000)
    breakers = [wrap(anthropic), wrap(openai), wrap(gemini)]
    anthropic_breaker = breakers[0]
    router = LLMRouter(providers=breakers)

    req = {
        "messages": [{"type": "system", "content": "You are a coding bot"}],
        "tools": [{
            "tool_id": "Tool_123",
            "name": "read_file",
            "description": "Read a file with name and type",
            "arguments": {"file_name": "str", "file_type": "str"},
        }],
    }

    phase("1. All healthy: every request goes to anthropic (priority 1)")
    send_many(router, "healthy", 3, req)

    phase("2. anthropic fails 1 in 10: error rate > 5% => shed 10% of its traffic to openai")
    anthropic.set_script(([OK] * 9 + [ErrorType.OUTAGE]) * 3)
    send_many(router, "flaky", 12, req)

    phase("3. anthropic fails 1 in 3: error rate > 25% => shed 70% of its traffic to openai")
    anthropic.set_script([OK, OK, ErrorType.OUTAGE])
    send_many(router, "degraded", 10, req)

    phase("4. anthropic outage: error rate > 40% => breaker trips, anthropic is no longer called")
    anthropic.set_script([ErrorType.OUTAGE])
    send_until(router, "outage", req, done=lambda: anthropic_breaker.status == CircuitStatus.OPEN)
    calls_before = anthropic.calls
    send_many(router, "while-open", 3, req)
    logger.info("anthropic calls while OPEN: %d", anthropic.calls - calls_before)

    phase(f"5. anthropic recovers: after the {COOLDOWN_SECONDS}s cooldown one probe succeeds and traffic returns")
    anthropic.set_script([OK])
    logger.info("sleeping %ss for the cooldown...", COOLDOWN_SECONDS)
    time.sleep(COOLDOWN_SECONDS)
    send_many(router, "recovered", 3, req)

    phase("6. Bad request: returned at once, not retried elsewhere, not counted against anthropic")
    anthropic.set_script([ErrorType.BAD_REQUEST, OK])
    send(router, "bad-request", req)
    send(router, "after-bad-request", req)

    phase("7. Context too long for anthropic (200k): openai (128k) is skipped, gemini (1M) serves it")
    anthropic.set_script([ErrorType.CONTEXT_SIZE_EXCEEDED, OK])
    send(router, "huge-prompt", req)

    phase("8. Every provider down: each breaker trips, then requests fail fast with no provider calls")
    logger.info("sleeping %ss so earlier successes leave every provider's window...", POLICY_WINDOW_SECONDS)
    time.sleep(POLICY_WINDOW_SECONDS)
    for provider in (anthropic, openai, gemini):
        provider.set_script([ErrorType.TIMEOUT])
    send_until(router, "all-down", req, done=lambda: all(b.status == CircuitStatus.OPEN for b in breakers))
    calls_before = anthropic.calls + openai.calls + gemini.calls
    send(router, "fail-fast", req)
    logger.info("provider calls for the last request: %d", anthropic.calls + openai.calls + gemini.calls - calls_before)

    phase("Final breaker states")
    for breaker in breakers:
        logger.info("%-10s %s", breaker.name, breaker.status.value)
