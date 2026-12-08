"""
LLM Router with per-provider circuit breakers.

Assumptions / answers to clarifying questions:
- Single process, many threads call the router concurrently. No Redis, no HTTP server.
- Providers are tried in a fixed priority order (Anthropic -> OpenAI -> Gemini).
- Real provider HTTP calls are out of scope; simulated / scripted providers stand in for them.
- Providers either return a successful Outcome or raise ProviderError. They never return errors.
- Each provider is wrapped in its own CircuitBreaker with its own TripPolicy. The router does not
  know breakers exist: it only sees Provider plus CircuitOpenError / ProviderError.
- Health is measured as the error rate over a rolling window of 1-second buckets. Below a minimum
  number of requests the policy does not shed.
- Threshold levels shed a share of traffic to the next provider; the top level trips the breaker.
  Which requests get shed is decided by hash(request_id), so the same request id gets the same
  decision within one process (Python string hashes differ between processes).
- The last provider never sheds: there is nowhere left to send that traffic.
- After a cooldown the breaker lets up to `max_probes` requests through. One successful probe
  closes the circuit and clears the policy window; one failed probe re-opens it.
- BAD_REQUEST is the caller's fault: it is returned immediately and not tried on other providers.
- CONTEXT_SIZE_EXCEEDED is only retried on a later provider with a larger context window.
- If every provider fails or rejects, the router raises AllProvidersFailedError listing each reason.
  When every breaker is open this happens without any provider call (fail fast).
- Out of scope: sharing breaker state across instances, request/token rate limiting,
  per-call timeouts / overall deadline (no real network calls).
"""

from provider import Provider, Outcome, ErrorType, ProviderError
from circuit_breaker import CircuitOpenError

import logging
from typing import Sequence

logger = logging.getLogger(__name__)


class AllProvidersFailedError(Exception):
    """Every provider failed or rejected the request. `attempts` holds (provider name, reason)."""

    def __init__(self, attempts: list[tuple[str, str]]) -> None:
        summary = ", ".join(f"{name}={reason}" for name, reason in attempts)
        super().__init__(f"All providers failed: {summary}")
        self.attempts = attempts


class LLMRouter:

    def __init__(self, providers: Sequence[Provider]):
        # Holds no shared mutable state, so it needs no lock.
        self.providers = providers

    def call(self, request_id: str, body: dict) -> Outcome:
        attempts: list[tuple[str, str]] = []
        # After a context-size error, only providers with a bigger window are worth trying.
        min_context_tokens = 0

        for index, provider in enumerate(self.providers):
            if provider.max_context_tokens <= min_context_tokens:
                attempts.append((provider.name, "CONTEXT_WINDOW_TOO_SMALL"))
                logger.info("request %s: skipping %s (context window %d too small)", request_id, provider.name, provider.max_context_tokens)
                continue

            is_last = index == len(self.providers) - 1
            try:
                response = provider.call(request_id, body, allow_shed=not is_last)
                logger.info("request %s served by %s", request_id, provider.name)
                return response

            except CircuitOpenError as e:
                attempts.append((provider.name, e.reason.value))
                logger.info("request %s: %s rejected (%s), trying next", request_id, provider.name, e.reason.value)

            except ProviderError as e:
                attempts.append((provider.name, e.error_type.value))

                if e.error_type == ErrorType.BAD_REQUEST:
                    logger.warning("request %s: bad request at %s, not retrying", request_id, provider.name)
                    raise

                if e.error_type == ErrorType.CONTEXT_SIZE_EXCEEDED:
                    min_context_tokens = provider.max_context_tokens
                    if not self._has_bigger_context(index, min_context_tokens):
                        logger.warning("request %s: context too long for every provider", request_id)
                        raise

                logger.warning("request %s: %s failed (%s), trying next", request_id, provider.name, e.error_type.value)

        logger.error("request %s: all providers failed %s", request_id, attempts)
        raise AllProvidersFailedError(attempts)

    def _has_bigger_context(self, index: int, tokens: int) -> bool:
        return any(p.max_context_tokens > tokens for p in self.providers[index + 1:])
