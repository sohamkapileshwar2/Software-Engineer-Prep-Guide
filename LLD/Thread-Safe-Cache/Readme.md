# Thread-Safe In-Memory Cache with TTL

A low-level design (LLD) problem: build an in-memory key-value cache that

1. is **safe to use from many threads at once**,
2. supports a **time-to-live (TTL)** per entry, and
3. **automatically cleans up** expired entries in the background.

This README goes from the high-level design down to the details, and ends with the interview angles (trade-offs, follow-ups, and how to talk about it).

---

## Table of Contents

1. [Problem statement](#1-problem-statement)
2. [High-level design](#2-high-level-design)
3. [File layout](#3-file-layout)
4. [Deep dive: `CacheEntry`](#4-deep-dive-cacheentry)
5. [Deep dive: lock striping](#5-deep-dive-lock-striping)
6. [Deep dive: put / get / remove](#6-deep-dive-put--get--remove)
7. [Deep dive: expiration (lazy + active)](#7-deep-dive-expiration-lazy--active)
8. [Deep dive: the cleanup thread lifecycle](#8-deep-dive-the-cleanup-thread-lifecycle)
9. [Concurrency walkthrough](#9-concurrency-walkthrough)
10. [Testing](#10-testing)
11. [Bug found by the tests](#11-bug-found-by-the-tests)
12. [Trade-offs and known limitations](#12-trade-offs-and-known-limitations)
13. [Interview Q&A and follow-ups](#13-interview-qa-and-follow-ups)
14. [How to run](#14-how-to-run)

---

## 1. Problem statement

Design a cache with this API:

```python
cache.put(key, value, ttl)   # store value, expires ttl seconds from now
cache.get(key)               # value if present and not expired, else None
cache.remove(key)            # True if something was removed, else False
cache.shutdown()             # stop background cleanup
```

Requirements:

| Requirement | Meaning |
|---|---|
| Thread safety | Many threads call `put/get/remove` concurrently with no corruption, lost updates, or exceptions |
| TTL | Every entry has its own lifetime. After it passes, `get` must behave as if the key does not exist |
| Expiry cleanup | Expired entries must not pile up forever if nobody reads them (memory leak) |
| Good concurrency | Threads touching *different* keys should not block each other more than necessary |

---

## 2. High-level design

```
                          ThreadSafeCache
   ┌───────────────────────────────────────────────────────────────┐
   │                                                               │
   │   key ──hash(key) % 16──► picks a stripe                      │
   │                                                               │
   │   stripe 0   stripe 1   stripe 2   ...   stripe 15            │
   │  ┌────────┐ ┌────────┐ ┌────────┐       ┌────────┐            │
   │  │ Lock 0 │ │ Lock 1 │ │ Lock 2 │       │Lock 15 │            │
   │  ├────────┤ ├────────┤ ├────────┤       ├────────┤            │
   │  │ dict   │ │ dict   │ │ dict   │       │ dict   │            │
   │  │ k→Entry│ │ k→Entry│ │ k→Entry│       │ k→Entry│            │
   │  └────────┘ └────────┘ └────────┘       └────────┘            │
   │                                                               │
   │   Background daemon thread: every N seconds, walk each        │
   │   stripe (holding its lock) and delete expired entries.       │
   └───────────────────────────────────────────────────────────────┘
```

Four design decisions drive everything:

1. **Store entries as `CacheEntry` objects**, each carrying its own absolute expiry time.
2. **Lock striping**: instead of one global lock (simple but a bottleneck) or one lock per key (memory-heavy, hard to manage), split the data into a fixed number of *stripes*. Each stripe is a plain `dict` guarded by its own `Lock`.
3. **Two-layer expiration**:
   * **Lazy**: `get` checks expiry and deletes the entry if expired. Guarantees correctness, since a client never sees a stale value.
   * **Active**: a background thread sweeps and deletes expired entries. Guarantees memory is reclaimed even for keys nobody reads again.
4. **Monotonic clock** (`time.monotonic()`), not wall-clock, so system clock changes (NTP, DST, manual changes) cannot make entries expire early or live forever.

---

## 3. File layout

```
Thread-Safe-Cache/
├── cache_entry.py   # CacheEntry: value + expiry timestamp
├── cache.py         # ThreadSafeCache: striped locks, put/get/remove, cleanup thread
├── main.py          # Concurrency + TTL test harness (50-thread pool)
└── Readme.md        # this file
```

---

## 4. Deep dive: `CacheEntry`

```python
class CacheEntry:

    def __init__(self, key: str, value: Any, ttl_seconds: int) -> None:
        self.key = key
        self.value = value
        self.expiration_timestamp = time.monotonic() + ttl_seconds

    def isExpired(self):
        return time.monotonic() > self.expiration_timestamp
```

Key points:

* The TTL is converted to an **absolute deadline** at creation time (`now + ttl`). Checking expiry later is a single comparison, with no need to remember when the entry was created.
* `time.monotonic()` is a clock that **only moves forward** and is unaffected by system time adjustments. `time.time()` could jump backwards or forwards and break TTL semantics.
* The entry is **effectively immutable** after creation. `put` on an existing key creates a *new* entry and replaces the old one, rather than mutating. This means that once a reader has the entry reference, its fields never change underneath it.

---

## 5. Deep dive: lock striping

### The problem with the obvious approaches

| Approach | Problem |
|---|---|
| One global `Lock` around one `dict` | Correct, but **every operation serializes**. 50 threads spend most of the time waiting |
| One lock per key | Max parallelism, but needs a lock-per-key map (which itself needs a lock), and memory grows with keys |
| No lock, rely on the GIL | Individual dict ops are atomic in CPython, but **compound operations** (check-then-delete, read-modify-write) are not. It is also an implementation detail, not a guarantee |

### Lock striping: the middle ground

Split the key space into `stripes` buckets (default 16). Each bucket has its own dict and its own lock.

```python
def __init__(self, stripes: int = 16, cleanup_interval = 1) -> None:
    self._stripes = stripes
    self._data = [{} for _ in range(stripes)]                 # one dict per stripe
    self._locks = [threading.Lock() for _ in range(stripes)]  # one lock per stripe
```

```python
def _idx(self, key: str):
    return hash(key) % self._stripes
```

* The same key **always** maps to the same stripe, so a given key is always protected by the same lock.
* Two keys in *different* stripes never contend. With 16 stripes and well-distributed hashes, up to 16 operations can run truly in parallel.
* Memory cost is fixed: 16 locks regardless of key count.

> **Why not just `dict` + `Lock` per key?** Striping bounds the number of locks. It trades a little extra contention (two unrelated keys can share a stripe) for simplicity and fixed memory. This is the same idea behind Java's old `ConcurrentHashMap` segments.

> **Tuning:** more stripes means less contention but more memory and a bit more cleanup overhead. A common rule of thumb is a small multiple of the expected concurrent thread count.

---

## 6. Deep dive: put / get / remove

All three follow the same pattern: **compute the stripe, take that stripe's lock, do the work.** No operation ever holds more than one stripe lock at a time, so **deadlock is impossible** (there is no lock ordering problem).

### put

```python
def put(self, key: str, value: Any, ttl):
    i = self._idx(key)
    entry = CacheEntry(key, value, ttl)   # built OUTSIDE the lock
    with self._locks[i]:
        self._data[i][key] = entry
```

The entry is constructed *before* acquiring the lock, so the critical section is as small as possible (just one dict assignment). Writing to an existing key silently overwrites it, and the new TTL replaces the old one.

### get

```python
def get(self, key: str):
    i = self._idx(key)
    with self._locks[i]:
        if not self._data[i].get(key):
            return None                          # missing

        cached_entry = self._data[i][key]
        if cached_entry.isExpired():
            del self._data[i][key]               # lazy removal
            return None                          # expired == missing

        return cached_entry.getValue()
```

Three outcomes: missing -> `None`; expired -> delete it and return `None`; valid -> return the value.

Why the whole thing is under one lock: the **check-then-act** (`is it expired?` then `delete it`) must be atomic. Without the lock, another thread could `put` a fresh value between the check and the delete, and we would delete the *new* value.

### remove

```python
def remove(self, key: str):
    i = self._idx(key)
    with self._locks[i]:
        return self._data[i].pop(key, None) is not None
```

`pop(key, None)` is a single atomic "remove if present". Returns `True` if the key existed, otherwise `False`.

---

## 7. Deep dive: expiration (lazy + active)

Why both? Each one alone has a hole.

| Strategy | Strength | Weakness if used alone |
|---|---|---|
| **Lazy only** (check in `get`) | Zero background cost. Never returns stale data | A key that is never read again stays in memory **forever** (memory leak) |
| **Active only** (background sweep) | Reclaims memory proactively | Between sweeps, an expired entry is still sitting there. A `get` right after expiry would return **stale data** |

Together:

* **Correctness** comes from lazy expiry in `get`.
* **Memory hygiene** comes from the background sweep.

This is the same model Redis uses (lazy expiry on access + periodic active expiry cycle).

```
 time ───────────────────────────────────────────────────────►
 put(k, ttl=2)         expires at t=2        cleaner sweep at t=3
      │                      │                       │
      ▼                      ▼                       ▼
  [ valid  ────────────────► ][ expired, still in dict ][ gone ]
                                  ▲
                                  └─ get(k) here: lazy check sees it's
                                     expired, deletes it, returns None
```

---

## 8. Deep dive: the cleanup thread lifecycle

```python
def __init__(self, stripes: int = 16, cleanup_interval = 1) -> None:
    ...
    self._cleanup_interval = cleanup_interval
    self._running = True                                          # 1. set flag FIRST
    self._cleaner = threading.Thread(target=self._cleanup_loop, daemon=True)
    self._cleaner.start()                                         # 2. THEN start thread
```

```python
def _cleanup_loop(self):
    while self._running:
        time.sleep(self._cleanup_interval)
        for i in range(self._stripes):
            with self._locks[i]:                                  # lock ONE stripe at a time
                dead = [k for k, e in self._data[i].items() if e.isExpired()]
                for k in dead:
                    del self._data[i][k]
```

```python
def shutdown(self):
    self._running = False
    self._cleaner.join(timeout=self._cleanup_interval + 1)
```

Details worth knowing:

* **`daemon=True`**: the cleaner will not keep the process alive. If the main program exits without calling `shutdown()`, the interpreter kills the thread instead of hanging.
* **Sweeps one stripe at a time**: the cleaner locks stripe 0, cleans it, releases, then stripe 1, and so on. Other threads can use the other 15 stripes while one is being cleaned. A global lock here would freeze the entire cache during every sweep.
* **Collect-then-delete** (`dead = [...]` then `del`): you must not delete from a dict while iterating it (`RuntimeError: dictionary changed size during iteration`), so we first gather the dead keys, then delete.
* **`shutdown()` flips a flag** and waits (bounded by `timeout`) for the thread to exit. Because the loop sleeps first, the thread may take up to one `cleanup_interval` to notice the flag.

---

## 9. Concurrency walkthrough

### Scenario A: two threads, different stripes (parallel)

```
Thread 1: put("a")  -> stripe 3 -> takes Lock 3 ┐
Thread 2: put("b")  -> stripe 9 -> takes Lock 9 ┘ run at the same time, no waiting
```

### Scenario B: two threads, same key (serialized)

```
Thread 1: put("a", 1)  -> Lock 3 acquired -> write -> release
Thread 2: put("a", 2)  -> waits for Lock 3 -> write -> release
Result: one of them wins cleanly. The value is 1 or 2, never corrupted
```

### Scenario C: reader vs cleaner on an expired key

```
Cleaner:   Lock 3 -> finds "a" expired -> deletes -> release
Thread X:  get("a") -> waits for Lock 3 -> key missing -> returns None
(or, if X goes first: X sees expired, deletes it, returns None; cleaner finds nothing)
```

Either order yields `None`. The lock makes the two actions mutually exclusive, so the entry is never double-deleted or half-deleted.

### Scenario D: why the lock must cover check + delete in `get`

```
WITHOUT the lock around check-then-delete:
  T1: get("a")  -> sees entry expired
  T2: put("a", fresh_value)       <- replaces entry
  T1: del data["a"]               <- deletes the FRESH value  (BUG)

WITH the lock: T2 cannot interleave inside T1's check+delete.
```

---

## 10. Testing

`main.py` runs a harness using a `ThreadPoolExecutor` with **50 threads**. Each test prints its actual result next to the expected value so you can eyeball it.

| # | Test | What it proves |
|---|---|---|
| 1 | 50 threads `put` 2000 keys (1000 long TTL, 1000 short TTL) | No lost writes: size is exactly 2000 |
| 2 | 50 threads `get` every key | Every key returns its own correct value |
| 3 | 5000 mixed put/get/remove ops on **one** hot key | No exceptions, no deadlock under max contention |
| 4 | Each thread overwrites its own key 100 times | Last write wins, with no torn or stale values |
| 5 | Sleep past the short TTL, then `get` | **Lazy expiry**: expired -> `None`, long TTL key still readable |
| 6 | Count raw entries in storage (never calling `get`) | **Cleanup job**: all `short_*` physically removed, all `long_*` kept |
| 7 | 3000 reads racing 500 keys expiring mid-test | Readers and cleaner never see corrupted or invalid data |

Test 6 is the important one for the cleaner: it inspects `cache._data` directly instead of calling `get()`, because `get()` would trigger lazy deletion and hide whether the background job works.

Expected output:

```
Executing Thread Safe Cache with TTL
[1] Concurrent puts   -> size=2000 (expected 2000)
[2] Concurrent reads  -> all correct=True (expected True)
[3] Mixed operations  -> exceptions=0 (expected 0)
[4] Last write wins   -> all final values 99=True (expected True)
[5] Sleeping 2.2s so short-TTL keys expire...
[5] Lazy expiry       -> short_0=None (expected None), long_0=0 (expected 0)
[6] Cleanup job       -> short_* left=0 (expected 0), long_* left=1000 (expected 1000)
[7] Reads vs expiry   -> all valid or None=True (expected True)
All tests done, cache shut down
```

---

## 11. Bug found by the tests

The first test run caught a real **initialization race**:

```python
# BUGGY
self._cleaner = threading.Thread(target=self._cleanup_loop, daemon=True)
self._cleaner.start()          # thread starts running immediately...
self._running = True           # ...but this flag is not set yet
```

The new thread could run `while self._running:` before `__init__` had set `_running`, raising `AttributeError`. The thread died silently, so the **cleanup never ran** (test 6 showed 999 expired keys still in storage).

Fix: **fully initialize all state before starting the thread** (shown in section 8). This is a classic rule: never start a thread from a constructor until every field it reads is set (and be careful about leaking `self` to other threads at all).

---

## 12. Trade-offs and known limitations

Worth knowing, because interviewers will probe these:

| Limitation | Detail | Possible improvement |
|---|---|---|
| **Cleanup holds a stripe lock while scanning** | A stripe with millions of entries blocks that stripe's readers and writers for the whole scan | Scan in small batches and release the lock between batches. Or sample a few keys per cycle like Redis does |
| **Full scan every cycle** | O(total entries) every `cleanup_interval`, even if nothing expired | Keep a **min-heap / priority queue ordered by expiry** so the cleaner only touches entries that are actually due |
| **Cleaner sleeps before first sweep and uses `sleep`** | `shutdown()` can wait up to one interval | Use `threading.Event.wait(timeout)` so shutdown wakes the thread instantly |
| **`get` returns `None` for both "missing" and "stored `None`"** | Ambiguous | Use a sentinel object, or return a `(found, value)` pair, or accept a default argument |
| **No max size / eviction** | Memory can still grow unboundedly with long TTLs | Add LRU/LFU eviction with a capacity |
| **Reads take an exclusive lock** | Readers on the same stripe block each other | Reader-writer locks (Python has none built in), or accept it since critical sections are tiny |
| **`hash()` of `str` is randomized per process** | Fine within one process (consistent), but stripe placement differs between runs | Not an issue for in-memory use. Use a stable hash if you ever shard across processes |
| **Python GIL** | CPU-bound threads do not run in parallel anyway | The locking is still required for correctness (compound operations). Real parallelism needs multiprocessing or another language |
| **Unused variable** | `now = time.monotonic()` in the cleaner loop is never used | Remove it |

---

## 13. Interview Q&A and follow-ups

**Q: Why not just use one lock?**
Correct but a bottleneck: all operations serialize. Striping lets operations on different stripes run in parallel while keeping memory bounded.

**Q: How do you pick the number of stripes?**
Trade-off between contention and overhead. A small power of two, or roughly the number of expected concurrent threads, is a common start. Beyond that you get diminishing returns, since more stripes means more memory and more locks to walk in the cleaner. Measure under realistic load.

**Q: Can deadlock happen?**
No. Every operation takes at most **one** lock at a time, so there is no cyclic wait. The cleaner also takes only one stripe lock at a time. If you ever needed an operation spanning multiple stripes (e.g. `clear()` or `size()`), you would acquire locks in a fixed order (stripe 0 -> 15) to avoid deadlock.

**Q: Why do you need both lazy and active expiry?**
Lazy gives correctness, because stale values are never returned. Active gives memory reclamation for keys nobody reads again. Each alone has a hole (stale data or a memory leak).

**Q: Why `time.monotonic()` instead of `time.time()`?**
Wall-clock time can jump (NTP sync, DST, manual changes), which would expire entries early or keep them alive too long. Monotonic time only moves forward.

**Q: Is `dict` already thread-safe in Python? Why lock at all?**
Single operations like `d[k] = v` are atomic under the CPython GIL, but it is an implementation detail. More importantly, our operations are **compound** (check expiry, then delete; iterate, then delete), and those are not atomic without a lock.

**Q: What if the cleaner takes too long on a huge cache?**
It only blocks one stripe at a time, but a huge stripe is still a long pause. Fixes: batch the scan and release the lock between batches, sample keys like Redis, or use an expiry min-heap so work is proportional to the number of *expired* items, not total items.

**Q: How would you add LRU eviction?**
Replace each stripe's `dict` with an `OrderedDict` (or dict + doubly linked list). Move the key to the end on `get`/`put`, and evict from the front when the stripe exceeds `capacity / stripes`. Because `get` now mutates order, it needs the exclusive lock, which it already takes.

**Q: How would you make it a distributed cache?**
Shard keys across nodes using **consistent hashing** (the same idea as `hash(key) % stripes`, but across machines), with replication for fault tolerance and a network protocol in front. TTL semantics would use per-node monotonic clocks, and expiry stays local to each node.

**Q: How would you test thread safety?**
Run many threads doing overlapping operations (as in `main.py`) and assert on invariants: no exceptions, no lost writes, last-write-wins, correct values, and expired entries physically removed. Note that concurrency tests can only *fail* to prove a bug. They cannot prove absence of bugs, so design reasoning (one lock per stripe, check-then-act under lock) matters as much as tests.

**Q: What bug did you hit?**
The initialization race in section 11: starting the cleanup thread before setting `_running`. Lesson: finish initializing all state before starting a thread that reads it.

---

## 14. How to run

```bash
cd Thread-Safe-Cache
python3 main.py
```

The run takes about 5 seconds because of the sleeps used to let TTLs expire.

Minimal usage:

```python
import time
from cache import ThreadSafeCache

cache = ThreadSafeCache(stripes=16, cleanup_interval=1)

cache.put("user:1", {"name": "Ada"}, ttl=5)   # lives for 5 seconds
print(cache.get("user:1"))                     # {'name': 'Ada'}

time.sleep(6)
print(cache.get("user:1"))                     # None (expired)

cache.remove("user:1")                         # False (already gone)
cache.shutdown()                               # stop the cleanup thread
```
