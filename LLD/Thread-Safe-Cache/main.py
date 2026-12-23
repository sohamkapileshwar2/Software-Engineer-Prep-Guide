import time
from concurrent.futures import ThreadPoolExecutor

from cache import ThreadSafeCache


if __name__ == "__main__":
    print("Executing Thread Safe Cache with TTL")

    NUM_THREADS = 50
    NUM_KEYS = 1000

    cache = ThreadSafeCache(stripes=16, cleanup_interval=1)
    pool = ThreadPoolExecutor(max_workers=NUM_THREADS)

    def total_entries():
        """Raw entry count across all stripes (bypasses get(), so no lazy expiry)."""
        return sum(len(stripe) for stripe in cache._data)

    def count_with_prefix(prefix):
        """How many keys starting with `prefix` are physically stored."""
        return sum(1 for stripe in cache._data for key in stripe if key.startswith(prefix))

    # ------------------------------------------------------------------
    # Test 1: concurrent writes
    # Each task writes one long-lived key (60s) and one short-lived key (2s).
    # ------------------------------------------------------------------
    def write_keys(i):
        cache.put(f"long_{i}", i, ttl=60)
        cache.put(f"short_{i}", i, ttl=2)

    list(pool.map(write_keys, range(NUM_KEYS)))
    print(f"[1] Concurrent puts   -> size={total_entries()} (expected {2 * NUM_KEYS})")

    # ------------------------------------------------------------------
    # Test 2: concurrent reads
    # Every key must return exactly the value that was written for it.
    # ------------------------------------------------------------------
    def read_keys(i):
        return cache.get(f"long_{i}") == i and cache.get(f"short_{i}") == i

    results = list(pool.map(read_keys, range(NUM_KEYS)))
    print(f"[2] Concurrent reads  -> all correct={all(results)} (expected True)")

    # ------------------------------------------------------------------
    # Test 3: mixed put / get / remove on ONE shared key
    # Maximum lock contention. Nothing should raise or deadlock.
    # ------------------------------------------------------------------
    def hammer_hot_key(i):
        cache.put("hot", i, ttl=60)
        cache.get("hot")
        if i % 3 == 0:
            cache.remove("hot")

    futures = [pool.submit(hammer_hot_key, i) for i in range(5000)]
    errors = [f.exception() for f in futures if f.exception() is not None]
    print(f"[3] Mixed operations  -> exceptions={len(errors)} (expected 0)")

    # ------------------------------------------------------------------
    # Test 4: last write wins
    # Each thread owns its own key and overwrites it 100 times (0..99).
    # The final stored value must be 99.
    # ------------------------------------------------------------------
    def overwrite_own_key(thread_id):
        for n in range(100):
            cache.put(f"owner_{thread_id}", n, ttl=60)

    list(pool.map(overwrite_own_key, range(NUM_THREADS)))
    all_last = all(cache.get(f"owner_{t}") == 99 for t in range(NUM_THREADS))
    print(f"[4] Last write wins   -> all final values 99={all_last} (expected True)")

    # ------------------------------------------------------------------
    # Test 5: lazy expiry
    # After the 2s TTL, get() must return None for short keys,
    # while long keys are still readable.
    # ------------------------------------------------------------------
    print("[5] Sleeping 2.2s so short-TTL keys expire...")
    time.sleep(2.2)
    print(f"[5] Lazy expiry       -> short_0={cache.get('short_0')} (expected None), "
          f"long_0={cache.get('long_0')} (expected 0)")

    # ------------------------------------------------------------------
    # Test 6: background cleanup job
    # We never call get() on the short keys here, so only the cleaner thread
    # can have removed them. Count what is physically left in storage.
    # ------------------------------------------------------------------
    time.sleep(1.5)  # give the cleaner at least one full cycle
    print(f"[6] Cleanup job       -> short_* left={count_with_prefix('short_')} (expected 0), "
          f"long_* left={count_with_prefix('long_')} (expected {NUM_KEYS})")

    # ------------------------------------------------------------------
    # Test 7: reads racing with expiry and cleanup
    # 500 keys expire after 1s. Readers hit them before, during and after
    # expiry. Every result must be a valid int or None, never garbage.
    # ------------------------------------------------------------------
    for i in range(500):
        cache.put(f"race_{i}", i, ttl=1)

    def read_with_delay(i):
        time.sleep(0.01 * (i % 150))  # spread reads over ~1.5s
        return cache.get(f"race_{i % 500}")

    values = list(pool.map(read_with_delay, range(3000)))
    all_valid = all(v is None or isinstance(v, int) for v in values)
    print(f"[7] Reads vs expiry   -> all valid or None={all_valid} (expected True)")

    pool.shutdown()
    cache.shutdown()
    print("All tests done, cache shut down")
