import queue
import threading
import time
import uuid

import pytest

from task import ScheduledTask, RecurringDefinition, TaskStatus
from scheduler import Scheduler
from dispatcher import Dispatcher
from workers import Worker


class FakeClock:

    def __init__(self, now):
        self.now = now

    def monotonic(self):
        return self.now


def noop():
    pass


def wait_for_tasks_or_fail(scheduler, timeout=1):
    """Runs wait_for_tasks in a thread so a test fails instead of hanging forever."""
    result = []
    waiter = threading.Thread(target=lambda: result.extend(scheduler.wait_for_tasks()), daemon=True)
    waiter.start()
    waiter.join(timeout)
    assert not waiter.is_alive(), "wait_for_tasks blocked: no task became due"
    return result


def test_dispatching_recurring_task_schedules_next_occurrence():
    clock = FakeClock(100)
    scheduler = Scheduler(clock)
    recurrence = RecurringDefinition(start_at=100, interval=5, executable=noop)

    scheduler.scheduleRecurrence(recurrence)
    tasks = wait_for_tasks_or_fail(scheduler)

    assert len(tasks) == 1
    assert tasks[0].run_at == 100
    assert tasks[0].recurrence_id == recurrence.id

    next_task = scheduler.task_map[recurrence.current_task_id]
    assert next_task.id != tasks[0].id
    assert next_task.run_at == 105
    assert next_task.status == TaskStatus.PENDING


def test_recurring_task_runs_again_after_interval():
    clock = FakeClock(100)
    scheduler = Scheduler(clock)
    recurrence = RecurringDefinition(start_at=100, interval=5, executable=noop)

    scheduler.scheduleRecurrence(recurrence)
    first = wait_for_tasks_or_fail(scheduler)[0]

    clock.now = 105
    second = wait_for_tasks_or_fail(scheduler)[0]

    assert second.id != first.id
    assert second.run_at == 105
    assert second.recurrence_id == recurrence.id


def test_two_recurrences_get_distinct_ids():
    scheduler = Scheduler(FakeClock(100))
    first = RecurringDefinition(start_at=100, interval=5, executable=noop)
    second = RecurringDefinition(start_at=100, interval=5, executable=noop)

    scheduler.scheduleRecurrence(first)
    scheduler.scheduleRecurrence(second)

    assert first.id != second.id


def test_cancel_recurrence_stops_future_runs():
    clock = FakeClock(100)
    scheduler = Scheduler(clock)
    recurrence = RecurringDefinition(start_at=100, interval=5, executable=noop)

    scheduler.scheduleRecurrence(recurrence)
    wait_for_tasks_or_fail(scheduler)
    next_task_id = recurrence.current_task_id

    scheduler.cancelRecurrence(recurrence.id)

    assert recurrence.cancelled
    assert recurrence.id not in scheduler.recurrences
    assert scheduler.task_map[next_task_id].status == TaskStatus.CANCELLED

    # Past the next occurrence: only the one-off task should come back
    scheduler.schedule(ScheduledTask("one-off", 106, noop))
    clock.now = 110
    tasks = wait_for_tasks_or_fail(scheduler)

    assert [t.id for t in tasks] == ["one-off"]


def test_dispatcher_survives_when_only_cancelled_tasks_are_due():
    clock = FakeClock(100)
    scheduler = Scheduler(clock)
    scheduler.schedule(ScheduledTask("cancelled", 50, noop))
    scheduler.cancel("cancelled")

    result = []
    waiter = threading.Thread(target=lambda: result.extend(scheduler.wait_for_tasks()), daemon=True)
    waiter.start()

    time.sleep(0.1)  # let the waiter pop the cancelled task and empty the heap
    scheduler.schedule(ScheduledTask("due", 90, noop))
    waiter.join(timeout=2)

    assert [t.id for t in result] == ["due"]


# --- Bug 1: invalid input must be rejected, not hang the dispatcher ---

@pytest.mark.parametrize("interval", [0, -5])
def test_recurrence_with_non_positive_interval_is_rejected(interval):
    scheduler = Scheduler(FakeClock(100))
    recurrence = RecurringDefinition(start_at=100, interval=interval, executable=noop)

    with pytest.raises(ValueError):
        scheduler.scheduleRecurrence(recurrence)

    assert scheduler.recurrences == {}
    assert scheduler.heap == []


def test_task_with_non_callable_executable_is_rejected():
    scheduler = Scheduler(FakeClock(100))

    with pytest.raises(ValueError):
        scheduler.schedule(ScheduledTask("bad", 100, executable=None))

    assert scheduler.task_map == {}


# --- Bug 2: a task cancelled after dispatch must not kill the worker ---

def test_start_task_on_task_cancelled_after_dispatch_returns_false_and_cleans_up():
    scheduler = Scheduler(FakeClock(100))
    scheduler.schedule(ScheduledTask("t", 100, noop))
    wait_for_tasks_or_fail(scheduler)   # now SCHEDULED, as if sitting in the queue

    scheduler.cancel("t")

    assert scheduler.start_task("t") is False
    assert "t" not in scheduler.task_map


def test_worker_survives_task_cancelled_after_dispatch():
    scheduler = Scheduler(FakeClock(100))
    task_queue = queue.Queue()
    threading.Thread(target=Worker(0, scheduler, task_queue).startLoop, daemon=True).start()

    ran = threading.Event()
    scheduler.schedule(ScheduledTask("cancelled", 100, noop))
    scheduler.schedule(ScheduledTask("good", 100, ran.set))
    for task in wait_for_tasks_or_fail(scheduler):
        if task.id == "cancelled":
            scheduler.cancel(task.id)
        task_queue.put(task)

    assert ran.wait(timeout=2), "worker died on the cancelled task and never ran the next one"


# --- Bug 3: cancelling one occurrence skips it; the recurrence keeps going ---

def test_cancelling_one_occurrence_skips_it_but_recurrence_continues():
    clock = FakeClock(100)
    scheduler = Scheduler(clock)
    recurrence = RecurringDefinition(start_at=100, interval=5, executable=noop)
    scheduler.scheduleRecurrence(recurrence)
    wait_for_tasks_or_fail(scheduler)                 # run at 100

    scheduler.cancel(recurrence.current_task_id)      # skip the run at 105

    clock.now = 110
    tasks = wait_for_tasks_or_fail(scheduler)

    assert [t.run_at for t in tasks] == [110]
    assert recurrence.id in scheduler.recurrences


# --- Bug 4: the dispatcher must never die ---

def test_tasks_with_same_run_at_and_different_id_types_do_not_crash():
    scheduler = Scheduler(FakeClock(100))
    scheduler.schedule(ScheduledTask("string-id", 100, noop))
    scheduler.schedule(ScheduledTask(uuid.uuid1(), 100, noop))

    assert len(wait_for_tasks_or_fail(scheduler)) == 2


class FlakyScheduler:
    """Raises on the first wait_for_tasks call, then returns a task."""

    def __init__(self, task):
        self.task = task
        self.calls = 0

    def wait_for_tasks(self):
        self.calls += 1
        if self.calls == 1:
            raise RuntimeError("boom")
        if self.calls == 2:
            return [self.task]
        threading.Event().wait()   # block forever afterwards


def test_dispatcher_keeps_running_after_an_exception():
    task = ScheduledTask("t", 100, noop)
    task_queue = queue.Queue()
    dispatcher = Dispatcher(FlakyScheduler(task), task_queue)
    threading.Thread(target=dispatcher.startLoop, daemon=True).start()

    assert task_queue.get(timeout=2) is task
