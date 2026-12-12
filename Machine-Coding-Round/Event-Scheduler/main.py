import threading
import uuid
import time
import queue

from task import ScheduledTask, RecurringDefinition, TaskStatus
from scheduler import Scheduler
from dispatcher import Dispatcher
from workers import Worker

if __name__ == "__main__":
    print("Event Scheduler Demo")

    scheduler = Scheduler(time)
    queue = queue.Queue()

    dispatcher = Dispatcher(scheduler, queue)
    workers = []
    for i in range(3):
        workers.append(Worker(
            i, scheduler, queue
        ))

    dispatcher_thread = threading.Thread(target=dispatcher.startLoop, args=(), daemon=True)
    worker_threads = [threading.Thread(target=worker.startLoop, args=(), daemon=True) for worker in workers]

    dispatcher_thread.start()
    for t in worker_threads:
        t.start()


    # Schedule 5 tasks
    tasks = []
    for i in range(3):

        scheduled_at = time.monotonic() + 15 * i
        task = ScheduledTask(
            id=uuid.uuid1(),
            run_at=scheduled_at,
            executable=lambda i=i, scheduled_at=scheduled_at : print(f"Executing Task {i}, scheduled time {scheduled_at}, current time {time.monotonic()}")
        )
        
        tasks.append(task)
        scheduler.schedule(task)

    # Let the 5 tasks above finish before starting the next demo
    time.sleep(15 * 2 + 2)


    # Demo 1: Recurring task every 5 seconds
    print("=== Demo 1: Recurring task every 5 seconds ===")

    recurrence = RecurringDefinition(
        start_at=time.monotonic(),
        interval=5,
        executable=lambda: print(f"Recurring task running, current time {time.monotonic()}")
    )
    scheduler.scheduleRecurrence(recurrence)

    # Let it run 5 times (t = 0, 5, 10, 15, 20), then stop it
    time.sleep(22)
    scheduler.cancelRecurrence(recurrence.id)
    print("Demo 1: Recurrence cancelled")


    # Demo 2: Schedule a task 30 seconds later, then cancel it
    print("=== Demo 2: Schedule a task for 30s later, then cancel it ===")

    demo2_task = ScheduledTask(
        id=uuid.uuid1(),
        run_at=time.monotonic() + 30,
        executable=lambda: print("Demo 2: ERROR - cancelled task ran!")
    )
    scheduler.schedule(demo2_task)
    scheduler.cancel(demo2_task.id)
    print(f"Demo 2: Task cancelled, status {demo2_task.status}")

    # Wait past its run time; nothing should print
    time.sleep(32)
    print("Demo 2: 32s passed, cancelled task did not run")


    # Demo 3: Recurring task every 5 seconds, cancelled after 3 runs
    print("=== Demo 3: Recurring task every 5s, cancelled after 3 runs ===")

    demo3_start = time.monotonic()
    demo3_runs = []

    def demo3_job():
        demo3_runs.append(time.monotonic())
        print(f"Demo 3: Run {len(demo3_runs)} at {time.monotonic() - demo3_start:.1f}s")

        if len(demo3_runs) == 3:
            scheduler.cancelRecurrence(demo3_recurrence.id)
            print("Demo 3: Recurrence cancelled after 3 runs")

    demo3_recurrence = RecurringDefinition(
        start_at=demo3_start,
        interval=5,
        executable=demo3_job
    )
    scheduler.scheduleRecurrence(demo3_recurrence)

    # Runs at 0, 5, 10s. Wait past 15s to show the 4th run never happens
    time.sleep(5 * 4 + 2)
    print(f"Demo 3: Total runs {len(demo3_runs)}")


    # Demo 4: Recurring task every 5 seconds, with one-off tasks in between its runs
    print("=== Demo 4: Recurring task every 5s with one-off tasks in between ===")

    demo4_start = time.monotonic()

    demo4_recurrence = RecurringDefinition(
        start_at=demo4_start,
        interval=5,
        executable=lambda: print(f"Demo 4: Recurring run at {time.monotonic() - demo4_start:.1f}s")
    )
    scheduler.scheduleRecurrence(demo4_recurrence)

    # One-off tasks land between the recurring runs (0, 5, 10, 15s)
    for offset in [2, 7, 12]:
        scheduler.schedule(ScheduledTask(
            id=uuid.uuid1(),
            run_at=demo4_start + offset,
            executable=lambda offset=offset: print(f"Demo 4: One-off task (+{offset}s) at {time.monotonic() - demo4_start:.1f}s")
        ))

    time.sleep(17)
    scheduler.cancelRecurrence(demo4_recurrence.id)
    print("Demo 4: Recurrence cancelled")


    # Demo 5: A new earlier task wakes up the dispatcher waiting on a far-away task
    print("=== Demo 5: Earlier task wakes up the dispatcher ===")

    demo5_start = time.monotonic()

    scheduler.schedule(ScheduledTask(
        id=uuid.uuid1(),
        run_at=demo5_start + 100,
        executable=lambda: print(f"Demo 5: 100s task ran at {time.monotonic() - demo5_start:.1f}s")
    ))
    print("Demo 5: Scheduled task for +100s, dispatcher now sleeping until then")

    time.sleep(5)

    scheduler.schedule(ScheduledTask(
        id=uuid.uuid1(),
        run_at=time.monotonic() + 2,
        executable=lambda: print(f"Demo 5: 2s task ran at {time.monotonic() - demo5_start:.1f}s (expected ~7s, not 100s)")
    ))
    print(f"Demo 5: Scheduled task for +2s at {time.monotonic() - demo5_start:.1f}s")

    # The +100s task is left in place; it will still run later while main sleeps below


    time.sleep(1000)