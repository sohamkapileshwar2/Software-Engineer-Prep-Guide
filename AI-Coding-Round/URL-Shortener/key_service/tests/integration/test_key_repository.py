import threading
from concurrent.futures import ThreadPoolExecutor

import pytest

from app.domain.key import Key
from app.repositories.postgres_key_repository import PostgresKeyRepository


@pytest.fixture
def repository(key_pool) -> PostgresKeyRepository:
    return PostgresKeyRepository(key_pool)


def make_keys(count: int) -> list[str]:
    return [f"{number:07d}" for number in range(count)]


def stored_keys(pool) -> list[Key]:
    with pool.connection() as connection:
        rows = connection.execute("SELECT unique_key, used FROM keys ORDER BY unique_key")
        return [Key(unique_key, used) for unique_key, used in rows]


def test_t2_9_concurrent_claims_never_return_the_same_key(repository):
    claimers, batch_size = 10, 20
    keys = make_keys(2000)
    repository.add_keys(keys)
    start = threading.Barrier(claimers)

    def claim_until_empty() -> list[str]:
        start.wait()
        claimed = []
        while batch := repository.claim_batch(batch_size):
            assert len(batch) <= batch_size
            claimed.extend(batch)
        return claimed

    with ThreadPoolExecutor(max_workers=claimers) as executor:
        futures = [executor.submit(claim_until_empty) for _ in range(claimers)]
        claimed = [key for future in futures for key in future.result()]

    # A claim can come back empty while others hold the last rows, so drain the rest.
    claimed.extend(repository.claim_batch(len(keys)))

    assert sorted(claimed) == keys


def test_t2_9_claim_skips_rows_locked_by_another_claim(repository, key_pool):
    keys = make_keys(4)
    repository.add_keys(keys)

    with ThreadPoolExecutor(max_workers=1) as executor, key_pool.connection() as other:
        locked = other.execute(
            "SELECT unique_key FROM keys ORDER BY unique_key LIMIT 2 FOR UPDATE"
        ).fetchall()

        # Must return while the other transaction is open. A claim that waits for
        # the lock times out here, and leaving the block then releases the lock.
        claimed = executor.submit(repository.claim_batch, len(keys)).result(timeout=5)

    assert sorted(claimed) == sorted(set(keys) - {key for (key,) in locked})


def test_t2_10_adding_a_key_twice_stores_it_once(repository, key_pool):
    assert repository.add_keys(["abc1234", "abc1234"]) == 1
    assert repository.add_keys(["abc1234"]) == 0

    assert stored_keys(key_pool) == [Key("abc1234", used=False)]


def test_t2_10_adding_a_used_key_does_not_reset_it(repository, key_pool):
    repository.add_keys(["abc1234"])
    repository.claim_batch(1)

    assert repository.add_keys(["abc1234"]) == 0

    assert stored_keys(key_pool) == [Key("abc1234", used=True)]


def test_t2_11_claim_returns_at_most_the_batch_size_and_never_repeats(repository):
    keys = make_keys(5)
    repository.add_keys(keys)

    batches = [repository.claim_batch(2) for _ in range(3)]

    assert [len(batch) for batch in batches] == [2, 2, 1]
    assert sorted(key for batch in batches for key in batch) == keys


def test_t2_11_empty_pool_returns_an_empty_batch(repository):
    assert repository.claim_batch(10) == []

    repository.add_keys(["abc1234"])
    repository.claim_batch(10)

    assert repository.claim_batch(10) == []


def test_t2_12_claim_marks_rows_as_used_and_keeps_them(repository, key_pool):
    repository.add_keys(make_keys(3))

    claimed = repository.claim_batch(2)

    stored = stored_keys(key_pool)
    assert len(stored) == 3
    assert {key.unique_key for key in stored if key.used} == set(claimed)


def test_t2_13_cleanup_deletes_used_keys_only(repository, key_pool):
    repository.add_keys(make_keys(3))
    claimed = repository.claim_batch(2)

    assert repository.delete_used() == 2

    remaining = stored_keys(key_pool)
    assert [key.used for key in remaining] == [False]
    assert remaining[0].unique_key not in claimed
