import sys
import time
from concurrent.futures import ThreadPoolExecutor

import pytest

from app.id_generator import EPOCH_MILLISECONDS, SnowflakeIdGenerator

START = EPOCH_MILLISECONDS + 1_000_000
IDS_PER_MILLISECOND = 4096


class FakeClock:
    """Stands in for the system clock. Sleeping moves it forward one millisecond."""

    def __init__(self, milliseconds: int) -> None:
        self.milliseconds = milliseconds
        self.sleep_count = 0

    def time(self) -> float:
        # Half a millisecond keeps float rounding from landing in the previous one.
        return (self.milliseconds + 0.5) / 1000

    def sleep(self, seconds: float) -> None:
        self.sleep_count += 1
        self.milliseconds += 1


@pytest.fixture
def clock(monkeypatch) -> FakeClock:
    clock = FakeClock(START)
    # The library reads the system clock directly.
    monkeypatch.setattr("snowflake.snowflake.time", clock.time)
    return clock


def make_generator(clock: FakeClock, node_id: int = 1) -> SnowflakeIdGenerator:
    generator = SnowflakeIdGenerator(node_id, sleep=clock.sleep)
    clock.milliseconds += 1  # Start on a millisecond with the whole sequence free.
    return generator


def timestamp_of(new_id: int) -> int:
    return (new_id >> 22) + EPOCH_MILLISECONDS


def node_of(new_id: int) -> int:
    return (new_id >> 12) & 0x3FF


def sequence_of(new_id: int) -> int:
    return new_id & 0xFFF


@pytest.fixture
def frequent_thread_switches():
    interval = sys.getswitchinterval()
    sys.setswitchinterval(1e-6)
    yield
    sys.setswitchinterval(interval)


def test_t2_1_concurrent_generation_yields_unique_ids(frequent_thread_switches):
    generator = SnowflakeIdGenerator(1)
    threads, ids_per_thread = 8, 5000

    with ThreadPoolExecutor(max_workers=threads) as executor:
        batches = executor.map(
            lambda _: [generator.next_id() for _ in range(ids_per_thread)], range(threads)
        )
        ids = [new_id for batch in batches for new_id in batch]

    assert len(set(ids)) == threads * ids_per_thread


class UnsafeGenerator:
    """Repeats IDs whenever two threads are inside it at once."""

    def __init__(self, node_id: int, epoch: int) -> None:
        self._last = 0

    def __next__(self) -> int:
        new_id = self._last + 1
        time.sleep(0.001)  # Lets other threads in between the read and the write.
        self._last = new_id
        return new_id


def test_t2_1_only_one_thread_at_a_time_uses_the_library(monkeypatch):
    # The real library rarely switches threads at a bad moment, so this one always does.
    monkeypatch.setattr("app.id_generator.SnowflakeGenerator", UnsafeGenerator)
    generator = SnowflakeIdGenerator(1)

    with ThreadPoolExecutor(max_workers=8) as executor:
        ids = list(executor.map(lambda _: generator.next_id(), range(40)))

    assert sorted(ids) == list(range(1, 41))


@pytest.mark.parametrize("node_id", [0, 513, 1023])
def test_t2_2_id_encodes_the_current_time_and_node_id(clock, node_id):
    generator = make_generator(clock, node_id)

    new_id = generator.next_id()

    assert timestamp_of(new_id) == clock.milliseconds
    assert node_of(new_id) == node_id
    assert sequence_of(new_id) == 0
    assert 0 < new_id < 2**63  # Fits a signed 64 bit column.


def test_t2_3_sequence_exhaustion_moves_to_the_next_millisecond(clock):
    generator = make_generator(clock)
    millisecond = clock.milliseconds
    first = [generator.next_id() for _ in range(IDS_PER_MILLISECOND)]
    assert clock.sleep_count == 0

    next_id = generator.next_id()

    assert {timestamp_of(new_id) for new_id in first} == {millisecond}
    assert clock.sleep_count == 1
    assert timestamp_of(next_id) == millisecond + 1
    assert sequence_of(next_id) == 0
    assert next_id > first[-1]


def test_t2_4_clock_moving_backwards_waits_and_never_repeats_an_id(clock):
    generator = make_generator(clock)
    before = generator.next_id()
    clock.milliseconds -= 5

    after = generator.next_id()

    assert clock.sleep_count == 5
    assert after > before
    assert timestamp_of(after) == timestamp_of(before)
