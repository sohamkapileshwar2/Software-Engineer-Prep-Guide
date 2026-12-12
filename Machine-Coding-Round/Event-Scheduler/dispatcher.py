import traceback

from scheduler import Scheduler
from queue import Queue


class Dispatcher:

    def __init__(self, scheduler: Scheduler, queue: Queue):
        self.scheduler = scheduler
        self.queue = queue

    def startLoop(self):
        while True:
            print(f"Running Dispatcher Loop")

            # If this thread dies, no task ever runs again: log and keep going
            try:
                tasks = self.scheduler.wait_for_tasks()
            except Exception:
                print("Dispatcher error while waiting for tasks:")
                traceback.print_exc()
                continue

            print(f"Got {len(tasks)} tasks")

            for task in tasks:
                self.queue.put(task)


