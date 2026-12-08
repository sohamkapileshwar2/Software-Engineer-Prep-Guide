LLM orchestrator with circuit breaker

You own the LLM routing layer for our agents. Every agent call goes through your router. Claude is the primary provider, OpenAI the secondary and Gemini the tertiary. Providers fail in different ways: full outages (5xx), rate limits (429), exhausted credits, and requests that are too large for the model. When a provider starts failing, stop sending it traffic, fail over to the next provider, and switch back automatically once it recovers. Many agent threads call your router at the same time.

Phase 1:
Each provider has a circuit breaker with CLOSED, OPEN and HALF_OPEN states.
The breaker opens when the error rate over a recent window crosses a threshold, and tests for recovery after a cooldown.
Requests fall back along the provider chain.
All thresholds are configurable.
The router is safe under concurrent calls.
Phase 2:
Each failure type gets its own handling. A request that's too large isn't the provider's fault. Exhausted credits won't fix themselves in seconds.
Tiered traffic:
Error rate above 5%: send 95% of traffic to OpenAI.
Error rate above 90%: reject most requests, but still send 5% each to Claude and OpenAI.
A request that fails mid-flight must still get an answer if another provider is healthy.
Phase 3:
Concurrent probes during HALF_OPEN.
Deterministic traffic splitting.
20 router instances: is a breaker local to each instance good enough?
How do you test time-based behaviour?