import logging
import os
import signal
import subprocess
import sys
import threading
from pathlib import Path

import pytest

from app.workers.click_worker import heartbeat, work

APP_ROOT = Path(__file__).resolve().parents[2]


class StopAfter:
    """Stop event that never sleeps and stops after a number of waits."""

    def __init__(self, waits: int) -> None:
        self._limit = waits
        self.waits: list[float] = []

    def is_set(self) -> bool:
        return len(self.waits) >= self._limit

    def wait(self, timeout: float) -> bool:
        self.waits.append(timeout)
        return self.is_set()


def start_workers(num_workers: int) -> tuple[subprocess.Popen, set[str]]:
    """Run the real command until every worker has logged a heartbeat.

    The interval is 60 seconds, so the process can only exit quickly if a stop
    interrupts the wait.
    """
    process = subprocess.Popen(
        [sys.executable, "-m", "app.workers.click_worker"],
        cwd=APP_ROOT,
        env={**os.environ, "NUM_WORKERS": str(num_workers), "WORKER_HEARTBEAT_SECONDS": "60"},
        stderr=subprocess.PIPE,
        text=True,
    )
    watchdog = threading.Timer(10, process.kill)  # Ends the read below if the workers hang.
    watchdog.start()
    seen: set[str] = set()
    for line in process.stderr:
        if "heartbeat" in line:
            seen.add(line.split("[")[1].split("]")[0])
        if len(seen) == num_workers:
            break
    watchdog.cancel()
    return process, seen


def test_t1_8_worker_logs_one_heartbeat_per_interval(caplog):
    caplog.set_level(logging.INFO)
    stop = StopAfter(waits=3)

    work(heartbeat, 5, stop)

    assert caplog.messages == ["heartbeat"] * 3
    assert stop.waits == [5, 5, 5]


@pytest.mark.parametrize("stop_signal", [signal.SIGINT, signal.SIGTERM])
def test_t1_9_signal_stops_all_workers_during_a_wait(stop_signal):
    process, _ = start_workers(3)
    try:
        process.send_signal(stop_signal)
        process.communicate(timeout=5)
    finally:
        process.kill()

    assert process.returncode == 0


def test_t1_12_each_worker_logs_under_its_own_id():
    process, seen = start_workers(3)
    process.kill()
    process.communicate()

    assert seen == {"worker-1", "worker-2", "worker-3"}


def test_t1_14_a_failing_task_is_logged_and_the_worker_continues(caplog):
    calls = []

    def failing_task() -> None:
        calls.append(1)
        raise RuntimeError("boom")

    work(failing_task, 5, StopAfter(waits=3))

    assert len(calls) == 3
    assert caplog.messages == ["task failed"] * 3
