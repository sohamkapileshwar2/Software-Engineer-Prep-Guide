from scheduler import Scheduler
from queue import Queue, Empty
from task import TaskStatus


class Worker:

    def __init__(self, id, scheduler: Scheduler, queue: Queue):
        self.id = id
        self.scheduler = scheduler
        self.queue = queue

    def startLoop(self):
        while True:
            print(f"Running Worker {self.id} Loop")

            try:
                task = self.queue.get(timeout=2)
            except Empty:
                continue

            if not self.scheduler.start_task(task.id):
                print(f"Task {task.id} was cancelled before it started, skipping")
                continue

            try:
                task.executable()
                self.scheduler.finish_task(task.id, TaskStatus.SUCCESS)
                print(f"Task {task.id} Executed successfully by worker {self.id}")
            except Exception as e:
                print(f"Task {task.id} failed: {e!r}")
                self.scheduler.finish_task(task.id, TaskStatus.FAILED)
                



