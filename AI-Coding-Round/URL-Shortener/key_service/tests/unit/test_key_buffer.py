from concurrent.futures import ThreadPoolExecutor

import pytest

from app.errors import KeyStoreUnavailable, NoKeyAvailable
from app.services.key_buffer import RETRY_AFTER_FAILURE_SECONDS
from tests.factories import FakeMonotonic, make_key_buffer, make_keys


def test_t3_1_concurrent_requests_never_receive_the_same_key():
    keys = make_keys(200)
    # A slow claim makes every thread arrive while the buffer is still empty.
    buffer, repository = make_key_buffer(keys, claim_seconds=0.05)

    with ThreadPoolExecutor(max_workers=20) as executor:
        handed_out = list(executor.map(lambda _: buffer.next_key(), range(len(keys))))

    assert sorted(handed_out) == keys
    assert len(repository.claimed_sizes) == 1


def test_t3_3_a_new_batch_is_claimed_when_the_current_one_runs_low():
    buffer, repository = make_key_buffer(
        make_keys(3), make_keys(3, start=3), batch_size=3, low_watermark=1
    )

    first_two = [buffer.next_key(), buffer.next_key()]
    assert repository.claimed_sizes == [3]

    rest = [buffer.next_key() for _ in range(4)]

    assert first_two + rest == make_keys(6)
    assert repository.claimed_sizes[:2] == [3, 3]


def test_t3_4_an_empty_pool_raises_no_key_available():
    buffer, _ = make_key_buffer()

    with pytest.raises(NoKeyAvailable):
        buffer.next_key()


def test_t3_4_keys_added_later_are_picked_up():
    buffer, _ = make_key_buffer([], make_keys(1))
    with pytest.raises(NoKeyAvailable):
        buffer.next_key()

    assert buffer.next_key() == "0000000"


def test_t3_17_held_keys_are_served_while_the_database_is_unavailable():
    buffer, _ = make_key_buffer(
        make_keys(3), error=KeyStoreUnavailable(), low_watermark=2
    )

    assert [buffer.next_key() for _ in range(3)] == make_keys(3)
    with pytest.raises(NoKeyAvailable):
        buffer.next_key()


def test_t3_17_a_failed_claim_is_not_repeated_until_the_wait_has_passed():
    monotonic = FakeMonotonic()
    buffer, repository = make_key_buffer(
        make_keys(5), error=KeyStoreUnavailable(), low_watermark=4, monotonic=monotonic
    )
    buffer.next_key()
    buffer.next_key()  # Runs low, and the claim fails.
    claims = len(repository.claimed_sizes)

    buffer.next_key()
    assert len(repository.claimed_sizes) == claims

    monotonic.seconds += RETRY_AFTER_FAILURE_SECONDS
    buffer.next_key()
    assert len(repository.claimed_sizes) == claims + 1
