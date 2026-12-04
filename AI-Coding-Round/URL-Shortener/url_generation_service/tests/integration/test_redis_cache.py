import uuid

import pytest
import redis

from app.clients.cache import CachedUrl, RedisUrlCache
from app.config import load_api_settings


@pytest.fixture
def client() -> redis.Redis:
    settings = load_api_settings({"SNOWFLAKE_NODE_ID": "1"})
    return redis.Redis.from_url(settings.redis_url, socket_timeout=1, socket_connect_timeout=1)


def new_code() -> str:
    return uuid.uuid4().hex[:7]


def test_t4_11_the_cache_stores_and_returns_external_id_and_long_url(client):
    cache = RedisUrlCache(client, ttl_seconds=300)
    code = new_code()

    cache.put(code, CachedUrl(42, "https://excalidraw.com"))

    assert cache.get(code) == CachedUrl(42, "https://excalidraw.com")
    assert client.get(code) is not None
    client.delete(code)


def test_t4_11_an_unknown_code_is_a_miss(client):
    assert RedisUrlCache(client, ttl_seconds=300).get(new_code()) is None


def test_t4_8_an_unreachable_redis_counts_as_a_miss_and_ignores_writes():
    down = redis.Redis(host="127.0.0.1", port=1, socket_timeout=0.2, socket_connect_timeout=0.2)
    cache = RedisUrlCache(down, ttl_seconds=300)

    cache.put("abc1234", CachedUrl(1, "https://x.example"))

    assert cache.get("abc1234") is None


def test_t4_8_a_corrupt_entry_counts_as_a_miss(client):
    code = new_code()
    client.set(code, "not json")

    assert RedisUrlCache(client, ttl_seconds=300).get(code) is None
    client.delete(code)


def test_t4_12_a_stored_entry_expires_within_the_jittered_ttl(client):
    cache = RedisUrlCache(client, ttl_seconds=300)
    code = new_code()

    cache.put(code, CachedUrl(42, "https://excalidraw.com"))

    assert 270 <= client.ttl(code) <= 330
    client.delete(code)
