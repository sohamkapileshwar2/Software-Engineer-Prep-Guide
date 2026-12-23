import threading
import time

from typing import Any

from cache_entry import CacheEntry

class ThreadSafeCache:

    def __init__(self, stripes: int = 16, cleanup_interval = 1) -> None:

        self._stripes = stripes # Stripe based locking
        self._data = [{} for _ in range(stripes)] # One hashmap per bucket
        self._locks = [threading.Lock() for _ in range(stripes)]
        self._cleanup_interval = cleanup_interval
        self._running = True
        self._cleaner = threading.Thread(target=self._cleanup_loop, daemon=True)
        self._cleaner.start()

    def _cleanup_loop(self):
        # print("Running Cleanup Job")
        while self._running:
            time.sleep(self._cleanup_interval)
            for i in range(self._stripes):
                with self._locks[i]:
                    now = time.monotonic()
                    dead = [k for k, e in self._data[i].items() if e.isExpired()]
                    for k in dead:
                        del self._data[i][k]

    def shutdown(self):
        self._running = False
        self._cleaner.join(timeout=self._cleanup_interval + 1)

    def _idx(self, key: str):
        return hash(key) % self._stripes

    def put(self, key: str, value: Any, ttl):
        i = self._idx(key)
        entry = CacheEntry(key, value, ttl) 
        with self._locks[i]:
            self._data[i][key] = entry 

    def get(self, key: str):
        i = self._idx(key)
        with self._locks[i]:
            if not self._data[i].get(key):
                # print(f"Key {key} does not exist in cache")
                return None

            cached_entry = self._data[i][key]
            if cached_entry.isExpired():
                del self._data[i][key]
                # print(f"Expired Cache Entry for key {key} lazily removed")
                return None

            return cached_entry.getValue()

    def remove(self, key: str):
        i = self._idx(key)
        with self._locks[i]:
            return self._data[i].pop(key, None) is not None
            


