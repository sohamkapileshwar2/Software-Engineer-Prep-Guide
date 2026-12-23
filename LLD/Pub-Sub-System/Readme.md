# In-Memory Pub/Sub System (Low Level Design)

A thread-safe, in-process publish/subscribe message broker in Python. Publishers send messages to named **topics**; every **subscriber** of that topic receives the message asynchronously on a worker thread pool. One failing subscriber never affects the publisher or other subscribers.

---

## Table of Contents

1. [Requirements](#1-requirements)
2. [High Level Design](#2-high-level-design)
3. [Project Layout](#3-project-layout)
4. [Component Deep Dive](#4-component-deep-dive)
5. [End-to-End Flow](#5-end-to-end-flow)
6. [Concurrency Design](#6-concurrency-design)
7. [Error Handling](#7-error-handling)
8. [Behaviour Guarantees and Edge Cases](#8-behaviour-guarantees-and-edge-cases)
9. [Running and Testing](#9-running-and-testing)
10. [Design Choices and Trade-offs (Interview Notes)](#10-design-choices-and-trade-offs-interview-notes)
11. [Known Limitations and How to Extend](#11-known-limitations-and-how-to-extend)
12. [Interview Cheat Sheet](#12-interview-cheat-sheet)

---

## 1. Requirements

**Functional**
- Create and remove topics.
- Subscribers can subscribe to / unsubscribe from a topic.
- Publishers publish a message to a topic; all current subscribers of that topic receive it.
- Different subscriber types (console, webhook, ...) plug in through one interface.

**Non-functional**
- **Thread-safe**: many publishers and many subscribe/unsubscribe calls can happen concurrently.
- **Non-blocking publish**: publisher returns without waiting for subscribers to process.
- **Fault isolation**: an exception in one subscriber must not break others or the publisher.
- **Extensible**: new subscriber types without touching the broker.

**Out of scope (deliberately)**: persistence, network transport, delivery ordering guarantees, retries, acknowledgements. See [Limitations](#11-known-limitations-and-how-to-extend).

---

## 2. High Level Design

```
 Publisher ──publish(topic, name, payload)──┐
                                            ▼
                                   ┌─────────────────┐
                                   │  PubSubSystem   │  facade / entry point
                                   │ topics: {name → │
                                   │          Topic} │
                                   └────────┬────────┘
                                            │ lookup topic by name
                                            ▼
                                   ┌─────────────────┐
                                   │      Topic      │
                                   │ subscribers:[…] │  copy-on-write list
                                   └────────┬────────┘
                                            │ broadcast(message):
                                            │ for each subscriber in snapshot
                                            ▼
                                   ┌─────────────────┐
                                   │MessageDispatcher│  wraps ThreadPoolExecutor
                                   └────────┬────────┘
                         submit(sub.onMessage, msg)  (one task per subscriber)
                    ┌───────────────┼───────────────┐
                    ▼               ▼               ▼
              Subscriber A    Subscriber B    Subscriber C      (run on worker threads)
              (Console)       (WebHook)       (anything implementing
                                               SubscriberInterface)
```

**Core idea:** the broker is a *fan-out* machine. `PubSubSystem` routes by topic name, `Topic` owns its subscriber list, `MessageDispatcher` turns each (message, subscriber) pair into an async task on a shared thread pool.

### Class diagram

```
 Publisher ───────uses──────▶ PubSubSystem ──owns──▶ MessageDispatcher
                                   │                       ▲
                                   │ owns 0..*             │ shared reference
                                   ▼                       │
                                 Topic ────────────────────┘
                                   │ holds 0..*
                                   ▼
                        «interface» SubscriberInterface
                            ▲                ▲
                  ConsoleSubscriber   WebHookSubscriber

 Message  (data object passed through the whole pipeline)
```

---

## 3. Project Layout

| File | Responsibility |
|------|----------------|
| `message.py` | `Message` data holder: name, payload, timestamp |
| `subscriber.py` | `SubscriberInterface` (ABC) + `ConsoleSubscriber`, `WebHookSubscriber` |
| `dispatcher.py` | `MessageDispatcher`: async delivery on a thread pool, error logging |
| `topic.py` | `Topic`: named channel, owns subscriber list, `broadcast` |
| `pub_sub_system.py` | `PubSubSystem`: facade, topic registry, lifecycle (`shutdown`) |
| `publisher.py` | `Publisher`: client helper that builds a `Message` and publishes |
| `main.py` | Flat test script (no classes/functions) exercising the system |

Dependency direction (no cycles): `publisher → pub_sub_system → topic → dispatcher → subscriber → message`.

---

## 4. Component Deep Dive

### 4.1 `Message`

```python
class Message:
    def __init__(self, message: str, payload: Dict[str, Any], timestamp: float) -> None:
        self.message = message      # logical name / type of the event
        self.payload = payload      # arbitrary data
        self.timestamp = timestamp  # set by Publisher via time.monotonic()
```

Plain data holder. Note the same `Message` instance is handed to **every** subscriber (no per-subscriber copy) — see [trade-offs](#10-design-choices-and-trade-offs-interview-notes).

### 4.2 `SubscriberInterface` (Strategy / Observer)

```python
class SubscriberInterface(ABC):
    @abstractmethod
    def onMessage(self, message: Message): ...
```

The only contract the broker knows about. `ConsoleSubscriber` prints; `WebHookSubscriber` is a stub for an HTTP callback. Adding Kafka/email/DB subscribers = new subclass, **zero broker changes** (Open/Closed Principle).

### 4.3 `MessageDispatcher`

```python
class MessageDispatcher:
    def __init__(self, workers: int) -> None:
        self.threadPool = ThreadPoolExecutor(max_workers=workers)

    def dispatch(self, message, subscriber):
        future = self.threadPool.submit(subscriber.onMessage, message)   # (1)
        future.add_done_callback(
            lambda f: self._handleResult(f, message, subscriber))        # (2)
        return future

    def _handleResult(self, future, message, subscriber):
        if future.cancelled():
            return
        exc = future.exception()                                         # (3)
        if exc is not None:
            logger.error("Subscriber %s failed on message %s",
                         subscriber, message, exc_info=exc)

    def shutdown(self, wait=True):
        self.threadPool.shutdown(wait=wait)
```

Key points:
1. **Pass the callable and its args separately.** `submit(subscriber.onMessage(message))` (the original bug) calls the method *immediately in the caller thread* and submits its return value (`None`). Correct: `submit(subscriber.onMessage, message)`.
2. **Done-callback** gives non-blocking error observation. The publisher never waits on `future.result()`.
3. `future.exception()` returns the exception (or `None`) without raising. Cancelled futures are checked first because `exception()` raises `CancelledError` for them.

This is the **only** place a thread pool exists, so the concurrency policy (pool size, retries, DLQ) lives in one class.

### 4.4 `Topic`

```python
class Topic:
    def __init__(self, name, dispatcher):
        self.name = name
        self.subscribers = []
        self.dispatcher = dispatcher
        self._write_lock = threading.Lock()

    def addSubscriber(self, subscriber):
        with self._write_lock:
            if subscriber in self.subscribers:
                return                               # idempotent
            new_list = self.subscribers[:]           # copy
            new_list.append(subscriber)
            self.subscribers = new_list              # atomic reference swap

    def removeSubscriber(self, subscriber):
        with self._write_lock:
            if subscriber not in self.subscribers:
                return                               # idempotent
            new_list = self.subscribers[:]
            new_list.remove(subscriber)
            self.subscribers = new_list

    def broadcast(self, message):
        snapshot = self.subscribers                  # one read, no lock
        for subscriber in snapshot:
            self.dispatcher.dispatch(message, subscriber)
```

This is the **copy-on-write (COW)** pattern: writers lock, copy, modify the copy, then swap the reference. Readers (`broadcast`) take a reference to whatever list is current and iterate it without any lock. Because a published list is never mutated afterwards, readers can never see a half-updated list or hit "list changed during iteration".

### 4.5 `PubSubSystem` (Facade)

```python
class PubSubSystem:
    def __init__(self, workers=5):
        self.topics = {}
        self._topic_write_lock = threading.Lock()
        self.dispatcher = MessageDispatcher(workers)

    def addTopic(self, topic_name):
        with self._topic_write_lock:
            if topic_name not in self.topics:        # never overwrite
                self.topics[topic_name] = Topic(topic_name, self.dispatcher)

    def removeTopic(self, topic_name):
        with self._topic_write_lock:
            self.topics.pop(topic_name, None)

    def _getTopic(self, topic_name):
        topic = self.topics.get(topic_name)
        if topic is None:
            raise ValueError(f"Topic '{topic_name}' does not exist")
        return topic

    def publish(self, topic_name, message):
        self._getTopic(topic_name).broadcast(message)
    # addSubscriber / removeSubscriber delegate the same way
    def shutdown(self, wait=True):
        self.dispatcher.shutdown(wait=wait)
```

- Single entry point; clients never touch `Topic` or the dispatcher directly.
- One shared `MessageDispatcher` for all topics (dependency-injected into each `Topic`).
- `addTopic` on an existing name is a no-op so subscribers are not silently lost.
- Lookups use `dict.get` (atomic in CPython) and fail loudly with `ValueError` for unknown topics.

### 4.6 `Publisher`

```python
class Publisher:
    def publish(self, topic, message_name, payload):
        message = Message(message_name, payload, time.monotonic())
        self.pub_sub_broker.publish(topic, message)
```

Thin client convenience: builds the `Message` and stamps it. `time.monotonic()` is good for measuring intervals but is **not** wall-clock time; use `time.time()` if you need real timestamps.

---

## 5. End-to-End Flow

`publisher.publish("news", "hello", {"id": 1})`:

1. `Publisher` creates `Message("hello", {"id": 1}, t)`.
2. `PubSubSystem.publish("news", msg)` → `_getTopic("news")` (raises `ValueError` if missing).
3. `Topic.broadcast(msg)` grabs the current `subscribers` list reference (snapshot).
4. For each subscriber: `MessageDispatcher.dispatch` → `threadPool.submit(sub.onMessage, msg)` and attaches a done-callback. Returns immediately.
5. Publisher call returns (typically before any subscriber has run).
6. Worker threads execute `sub.onMessage(msg)`. If one raises, the done-callback logs it; nothing propagates.

---

## 6. Concurrency Design

| Shared state | Writers | Readers | Protection |
|--------------|---------|---------|------------|
| `PubSubSystem.topics` (dict) | `addTopic`, `removeTopic` | every publish/subscribe call | Writers serialized by `_topic_write_lock`; readers lock-free (`dict.get` is atomic under CPython's GIL) |
| `Topic.subscribers` (list) | `addSubscriber`, `removeSubscriber` | `broadcast` | Writers serialized by per-topic `_write_lock` + **copy-on-write**; readers lock-free |
| `ThreadPoolExecutor` | `submit` from many publisher threads | worker threads | Thread-safe by design |

Why this works:
- **Read-heavy workload.** Publishes vastly outnumber subscribe/unsubscribe, so making reads lock-free and paying a copy on writes is the right trade.
- **Per-topic lock.** Subscribing to topic A never blocks subscribing to topic B.
- **Snapshot semantics.** A publish sees the subscriber list as of the moment of the snapshot. A subscriber added during a broadcast may miss that message; one removed during a broadcast may still receive it. This is acceptable and standard for pub/sub.
- **No lock held while delivering.** Locks only guard the list swap, never `onMessage`, so a slow subscriber can't block topic management.

Verified by `main.py` Test 7 (10 threads / 1000 concurrent publishes, none lost or duplicated) and Test 8 (subscriber removals racing with publishes, no crash).

> Caveat: lock-free reads rely on CPython's GIL making single reference reads/dict lookups atomic. On a free-threaded build or another language you would use a `ReadWriteLock`, `ConcurrentHashMap` / `CopyOnWriteArrayList`, or atomics.

---

## 7. Error Handling

Three layers:

1. **Subscriber exceptions** → caught by the `Future`, observed in `_handleResult`, logged with traceback. Publisher and sibling subscribers are unaffected (each subscriber is its own task).
2. **API misuse** → unknown topic raises `ValueError`; publishing after `shutdown()` raises `RuntimeError` (from `ThreadPoolExecutor`).
3. **Idempotent management ops** → removing an absent subscriber, adding a duplicate, re-adding a topic, removing a missing topic are all safe no-ops.

Alternative ways to handle subscriber errors (and why this one was chosen):

| Approach | Pros | Cons |
|----------|------|------|
| **Done-callback (chosen)** | Non-blocking, one central place for policy | Callback runs on a worker thread (or caller thread if already done) |
| try/except inside a `_safeDeliver` wrapper | Same effect, catch in worker | Extra wrapper method |
| `future.result()` | Re-raises exception | Blocks the publisher, defeats async |

Natural hook for retries / dead-letter queue / auto-unsubscribe of repeatedly failing subscribers: the `exc is not None` branch.

---

## 8. Behaviour Guarantees and Edge Cases

| Situation | Behaviour |
|-----------|-----------|
| Publish to topic with no subscribers | No-op |
| Publish to unknown topic | `ValueError` |
| Subscribe to unknown topic | `ValueError` |
| Subscribe same subscriber twice | Ignored (delivered once) |
| Unsubscribe absent subscriber | No-op |
| `addTopic` on existing name | No-op, subscribers kept |
| `removeTopic` on missing name | No-op |
| Subscriber raises | Logged; others still delivered |
| Publish after `shutdown()` | `RuntimeError` |
| Delivery to one subscriber | At-most-once, best effort, **no ordering guarantee** |

---

## 9. Running and Testing

```bash
cd Pub-Sub-System
python3 main.py
```

`main.py` is intentionally a flat script (no classes, no functions) with print statements per step. Test subscribers are `unittest.mock.Mock(spec=SubscriberInterface)` with `onMessage.side_effect = some_list.append` (records messages; `list.append` is thread-safe) or `= RuntimeError(...)` (always fails).

| Test | What it proves |
|------|----------------|
| 1 | Basic delivery |
| 2 | Fan-out to multiple subscribers |
| 3 | Topic isolation |
| 4 | Failing subscriber is isolated, error logged |
| 5 | `removeSubscriber` stops delivery |
| 6 | Edge cases: absent removal, duplicate add, unknown topic, re-add topic |
| 7 | 10 threads × 1000 publishes: no loss / no duplicates |
| 8 | Removals racing with publishes: no crash |
| 9 | `removeTopic` |
| end | Publish after shutdown raises |

Because delivery is async, tests "drain" by calling `threadPool.shutdown(wait=True)` and installing a fresh pool. A cleaner production design would expose a `dispatcher.drain()` or return/track futures.

---

## 10. Design Choices and Trade-offs (Interview Notes)

**Patterns used**: Observer/Pub-Sub (core), Strategy (`SubscriberInterface`), Facade (`PubSubSystem`), Dependency Injection (dispatcher into `Topic`), Copy-on-Write (subscriber list), Thread Pool / Executor (delivery).

| Decision | Chosen | Alternative | Why / Trade-off |
|----------|--------|-------------|-----------------|
| Delivery model | Async via thread pool | Synchronous loop in publisher | Publisher is not blocked by slow subscribers. Cost: no ordering, harder to test, needs error plumbing |
| Subscriber list protection | Copy-on-write + lock for writers | One lock for everything; `RLock`; ReadWriteLock | Lock-free reads on the hot path (publish). Cost: O(n) copy per subscribe/unsubscribe, memory churn. Ideal when reads ≫ writes |
| Pool scope | One shared pool for all topics/subscribers | Pool per topic or per subscriber | Simple, bounded threads. Cost: **head-of-line blocking**: one slow subscriber can occupy workers and starve others |
| Task granularity | One task per (message, subscriber) | One task per message looping subscribers | A failing/slow subscriber doesn't hold up siblings. Cost: more tasks |
| Error handling | Done-callback logging | Blocking `result()`, or swallow | Non-blocking and observable |
| Queue | `ThreadPoolExecutor`'s unbounded internal queue | Bounded queue + backpressure | Simplicity. Cost: fast publisher + slow subscriber = unbounded memory growth |
| Ordering | None | Per-subscriber single-thread executor / queue | Parallelism over ordering. Messages to one subscriber may run concurrently and out of order, so **subscribers must be thread-safe** |
| Message sharing | Same object to all subscribers | Deep copy / immutable message | Cheap. Cost: one subscriber mutating payload affects others |
| Delivery semantics | At-most-once, in-memory | At-least-once with ack + persistence | Simple. Cost: messages lost on crash or if a subscriber fails (no retry) |
| Unknown topic | Raise `ValueError` | Auto-create topic / silently ignore | Fail fast, surfaces typos. Kafka-style auto-create is a valid alternative |
| Topic ownership | `PubSubSystem` creates `Topic`s | Clients create `Topic` | Encapsulation, single registry |
| Pull vs push | Push (`onMessage`) | Subscribers poll a queue | Lower latency, simpler subscribers. Pull gives consumer-controlled backpressure |

**Bugs found in review and fixed (good to narrate in an interview):**
1. `submit(sub.onMessage(msg))` executed synchronously and submitted `None`. Fix: `submit(sub.onMessage, msg)`.
2. Ignored `Future` swallowed exceptions. Fix: done-callback.
3. Directly instantiated `Logger("name")`. Fix: `logging.getLogger`.
4. `topics[name]` raised raw `KeyError`; the `if topic:` check was dead code. Fix: `.get` + explicit `ValueError`.
5. `addTopic` overwrote existing topics and lost subscribers.
6. `removeSubscriber` raised on absent subscriber; duplicates caused double delivery.
7. No shutdown path → leaked worker threads.

---

## 11. Known Limitations and How to Extend

| Limitation | Extension |
|------------|-----------|
| No ordering per subscriber | Give each subscriber its own queue + single worker (actor model), or hash subscriber → one of N single-thread executors (preserves per-subscriber order, keeps bounded threads) |
| Head-of-line blocking / unbounded queue | Per-subscriber bounded queue; drop-oldest / block / reject policy for backpressure |
| No retry | In `_handleResult`: re-submit with exponential backoff and max attempts, then dead-letter queue |
| Bad subscribers keep failing | Circuit breaker or auto-unsubscribe after N consecutive failures |
| No persistence / replay | Append-only log per topic + consumer offsets (Kafka-style); enables at-least-once and replay |
| No delivery acknowledgment | Ack protocol + redelivery timeout |
| Fan-out filtering | Subscriber-side predicate / content-based routing, wildcard topics (`news.*`) |
| Mutable shared `Message` | Make `Message` a frozen dataclass; freeze or deep-copy payload |
| Test draining via pool swap | `dispatcher.drain()` using tracked futures or `Condition`/counter |
| Distributed deployment | Replace in-memory registry with a network broker (Kafka, Redis Streams, NATS, SQS+SNS) |
| Sync `shutdown` only | Graceful shutdown with timeout, `cancel_futures=True` |

---

## 12. Interview Cheat Sheet

**30-second pitch:** "A facade (`PubSubSystem`) routes by topic name to `Topic` objects. Each topic keeps a copy-on-write subscriber list so publishes are lock-free. Publishing snapshots the list and submits one task per subscriber to a shared thread pool via a `MessageDispatcher`, so publishing is non-blocking and one subscriber's failure is isolated and logged through a Future done-callback."

**Questions to expect and short answers**

- *Why copy-on-write?* Reads (publish) dominate; avoids locking the hot path and avoids concurrent-modification errors. Writes pay O(n).
- *What if a subscriber is slow?* It occupies a worker; with a shared pool it can starve others. Fix: per-subscriber queues / bounded queues / separate pools.
- *Is ordering guaranteed?* No. Thread pool can run two messages for the same subscriber in parallel or reordered. Fix: per-subscriber serial executor.
- *Delivery guarantee?* At-most-once, in-memory. For at-least-once you need persistence, acks, retries.
- *What if a subscriber throws?* Isolated in its own Future; logged in the done-callback; can add retry/DLQ there.
- *Subscribe during publish?* Publish uses a snapshot; the new subscriber may miss that message, a removed one may still get it. Eventually consistent view, never corrupt.
- *Why not one lock around everything?* Serializes all publishes and lets slow work contend with management ops. (We never hold a lock while calling subscribers.)
- *Is it safe without the GIL?* Reads rely on atomic reference/dict reads; use proper concurrent collections/RW locks elsewhere.
- *Backpressure?* None today; unbounded executor queue. Use a bounded queue and a policy (block/drop/reject).
- *How to scale beyond one process?* Swap the dispatcher for a network transport/broker; keep `SubscriberInterface` and topic abstraction.
- *Push vs pull?* Push here. Pull (consumer polls) gives consumer-controlled pace like Kafka.
- *How would you test async code?* Drain the pool / wait on futures, assert on thread-safe recorders, hammer with many threads (Tests 7, 8).
- *Pitfall to avoid when coding it live:* `submit(fn(args))` vs `submit(fn, args)`; swallowing exceptions in ignored futures; mutating a list while iterating it; holding a lock while calling user callbacks.

**Order to present in an interview:** requirements → entities (Message, Subscriber, Topic, Broker) → class diagram → publish flow → concurrency (what's shared, how protected) → failure handling → trade-offs and extensions (ordering, backpressure, persistence, retries).
