import time
from typing import Any

class CacheEntry:

    def __init__(self, key: str, value: Any, ttl_seconds: int) -> None:
        self.key = key
        self.value = value
        self.expiration_timestamp = time.monotonic() + ttl_seconds

    def getKey(self):
        return self.key

    def getValue(self):
        return self.value

    def getExpiration(self):
        return self.expiration_timestamp

    def isExpired(self):
        return time.monotonic() > self.expiration_timestamp