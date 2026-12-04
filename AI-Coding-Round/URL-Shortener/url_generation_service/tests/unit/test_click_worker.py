import logging
import os
import signal
import subprocess
import sys
import threading
from pathlib import Path

import pytest

from app.domain.click_event import encode_click
from app.workers.click_aggregator import ClickAggregator
from app.workers.click_worker import ClickWorker
from tests.factories import StubClickRepository

APP_ROOT = Path(__file__).resolve().parents[2]


class FakeMessage:
    def __init__(self, value: bytes | None, error: str | None = None) -> None:
        self._value = value
        self._error = error

    def value(self):
        return self._value

    def error(self):
        return self._error


class FakeConsumer:
    """Hands out one list of messages per consume call, then empty lists."""

    def __init__(self, batches=()) -> None:
        self._batches = list(batches)
        self.commits = 0
        self.consume_calls = 0
        self.on_consume = None  # Runs before each consume call.
        self.at_commit = None  # Runs at each commit.

    def consume(self, num_messages, timeout):
        self.consume_calls += 1
        if self.on_consume:
            self.on_consume()
        return self._batches.pop(0) if self._batches else []

    def commit(self, asynchronous):
        assert asynchronous is False
        if self.at_commit:
            self.at_commit()
        self.commits += 1

    def close(self):
        pass


class Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


def clicks(*url_ids):
    return [FakeMessage(encode_click(url_id)) for url_id in url_ids]


def make_worker(consumer, repository=None, max_messages=3, clock=None, heartbeat_seconds=5.0):
    repository = repository or StubClickRepository()
    clock = clock or Clock()
    aggregator = ClickAggregator(
        repository, max_messages, 5.0, clock=clock, sleep=lambda _: None
    )
    return ClickWorker(consumer, aggregator, heartbeat_seconds, clock=clock), repository


def test_t5_6_offsets_are_committed_only_after_every_increment_succeeds():
    repository = StubClickRepository()
    consumer = FakeConsumer([clicks(1, 1, 2)])
    consumer.at_commit = lambda: setattr(consumer, "counts_at_commit", dict(repository.counts))
    worker, _ = make_worker(consumer, repository)

    worker.step()

    assert consumer.commits == 1
    assert consumer.counts_at_commit == {1: 2, 2: 1}


def test_t5_6_nothing_is_committed_while_an_increment_keeps_failing():
    consumer = FakeConsumer([clicks(1, 1, 2)])
    worker, repository = make_worker(consumer, StubClickRepository({2: 99}))

    worker.step()
    worker.step()

    assert consumer.commits == 0


def test_t5_6_a_later_step_commits_once_the_failure_clears():
    consumer = FakeConsumer([clicks(1, 2, 2)])
    repository = StubClickRepository({2: 3})  # Fails the first three attempts, then works.
    worker, _ = make_worker(consumer, repository)

    worker.step()
    assert consumer.commits == 0
    worker.step()

    assert consumer.commits == 1
    assert repository.counts == {1: 1, 2: 2}


def test_t5_6_nothing_is_committed_before_the_batch_is_due():
    consumer = FakeConsumer([clicks(1)])
    worker, repository = make_worker(consumer, max_messages=3)

    worker.step()

    assert consumer.commits == 0
    assert repository.calls == []


def test_t5_8_a_crash_before_the_commit_replays_the_batch():
    # The first worker writes the counts, then dies before its commit lands.
    repository = StubClickRepository()
    first = FakeConsumer([clicks(1, 1, 2)])

    def crash():
        raise RuntimeError("killed")

    first.at_commit = crash
    worker, _ = make_worker(first, repository)
    with pytest.raises(RuntimeError):
        worker.step()
    assert first.commits == 0

    # Kafka delivers the uncommitted batch again, to a new worker.
    second = FakeConsumer([clicks(1, 1, 2)])
    make_worker(second, repository)[0].step()

    assert second.commits == 1
    assert repository.counts == {1: 4, 2: 2}  # At least once: counted twice.


def test_t5_9_a_malformed_message_does_not_block_the_batch():
    batch = [FakeMessage(b"garbage"), FakeMessage(None, error="broker down"), *clicks(1, 1)]
    consumer = FakeConsumer([batch])
    worker, repository = make_worker(consumer, max_messages=3)

    worker.step()

    assert repository.counts == {1: 2}
    assert consumer.commits == 1


def test_t5_5_the_worker_flushes_when_the_time_limit_passes():
    clock = Clock()
    consumer = FakeConsumer([clicks(1)])
    worker, repository = make_worker(consumer, clock=clock, max_messages=100)

    worker.step()
    assert consumer.commits == 0
    clock.now = 5
    worker.step()

    assert consumer.commits == 1
    assert repository.counts == {1: 1}


def test_t5_11_the_worker_logs_a_heartbeat_per_interval_while_idle_and_while_consuming(caplog):
    caplog.set_level(logging.INFO, logger="click_worker")
    clock = Clock()
    consumer = FakeConsumer([[], clicks(1), [], [], clicks(1)])
    worker, _ = make_worker(consumer, clock=clock, max_messages=100, heartbeat_seconds=5)

    for now in (0, 1, 4.9, 5, 9.9, 10):  # Idle, consuming, idle, idle, consuming, idle
        clock.now = now
        worker.step()

    assert caplog.messages.count("heartbeat") == 3  # At 0, 5 and 10.


def test_t1_14_a_failing_step_is_logged_and_the_worker_continues(caplog):
    stop = threading.Event()
    consumer = FakeConsumer()
    calls = []

    def failing_then_stop():
        calls.append(1)
        if len(calls) == 3:
            stop.set()
        raise RuntimeError("boom")

    consumer.on_consume = failing_then_stop
    worker, _ = make_worker(consumer)
    stop.wait = lambda timeout: False  # No real pause in the test.

    worker.run(stop)

    assert len(calls) == 3
    assert caplog.messages.count("step failed") == 3


def start_workers(num_workers: int) -> tuple[subprocess.Popen, set[str]]:
    """Run the real command until every worker has logged a heartbeat.

    The interval is 60 seconds, so the process can only exit quickly if a stop
    interrupts the wait. Needs Cassandra. Kafka does not need to be up.
    """
    process = subprocess.Popen(
        [sys.executable, "-m", "app.workers.click_worker"],
        cwd=APP_ROOT,
        env={
            **os.environ,
            "NUM_WORKERS": str(num_workers),
            "WORKER_HEARTBEAT_SECONDS": "60",
            "CLICK_CONSUMER_GROUP": "unit-test-group",
        },
        stderr=subprocess.PIPE,
        text=True,
    )
    watchdog = threading.Timer(15, process.kill)  # Ends the read below if the workers hang.
    watchdog.start()
    seen: set[str] = set()
    for line in process.stderr:
        if "heartbeat" in line:
            seen.add(line.split("[")[1].split("]")[0])
        if len(seen) == num_workers:
            break
    watchdog.cancel()
    return process, seen


@pytest.mark.parametrize("stop_signal", [signal.SIGINT, signal.SIGTERM])
def test_t1_9_signal_stops_all_workers(stop_signal):
    process, _ = start_workers(3)
    try:
        process.send_signal(stop_signal)
        process.communicate(timeout=10)
    finally:
        process.kill()

    assert process.returncode == 0


def test_t1_12_each_worker_logs_under_its_own_id():
    process, seen = start_workers(3)
    process.kill()
    process.communicate()

    assert seen == {"worker-1", "worker-2", "worker-3"}
