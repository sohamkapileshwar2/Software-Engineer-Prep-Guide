import heapq
import itertools
import threading

from task import ScheduledTask, RecurringDefinition, TaskStatus

class Scheduler:

    def __init__(self, clock):

        self.task_map = {}
        self.heap = []
        self.recurrences = {}
        self._lock = threading.RLock()
        self._condition_var = threading.Condition(self._lock)
        self._clock = clock
        # Tie-breaker for equal run_at, so the heap never compares task ids
        self._sequence = itertools.count()

    def schedule(self, task: ScheduledTask):

        if not isinstance(task.run_at, (int, float)):
            raise ValueError(f"Task {task.id} run_at must be a number, got {task.run_at!r}")
        if not callable(task.executable):
            raise ValueError(f"Task {task.id} executable must be callable")

        with self._lock:
            if task.id in self.task_map:
                raise Exception(f"Task {task.id} already scheduled")

            self.task_map[task.id] = task
            heapq.heappush(self.heap, (task.run_at, next(self._sequence), task.id))
            self._condition_var.notify()

    def scheduleRecurrence(self, recurrence: RecurringDefinition):

        # A non-positive interval would make every next occurrence already due,
        # spinning the dispatcher forever while it holds the lock
        if not isinstance(recurrence.interval, (int, float)) or recurrence.interval <= 0:
            raise ValueError(f"Recurrence interval must be a positive number, got {recurrence.interval!r}")
        if not callable(recurrence.executable):
            raise ValueError("Recurrence executable must be callable")

        with self._lock:
            if recurrence.id in self.recurrences:
                raise Exception(f"Recurrence {recurrence.id} already scheduled")

            self.recurrences[recurrence.id] = recurrence
            task = recurrence.getNextTask()
            self.schedule(task)

    def cancelRecurrence(self, recurrence_id):
        """
        Cancels a Recurrence
        """

        with self._lock:
            if recurrence_id not in self.recurrences:
                raise Exception(f"Cancel failed for recurrence {recurrence_id}. Does not exist.")

            recurrence = self.recurrences.pop(recurrence_id)
            recurrence.cancelled = True

            # The next occurrence is always queued ahead as PENDING; runs already
            # dispatched or executing are left to finish.
            next_task = self.task_map.get(recurrence.current_task_id)
            if next_task and next_task.status == TaskStatus.PENDING:
                next_task.status = TaskStatus.CANCELLED

    def cancel(self, task_id):
        """
        Cancels a Scheduled Task
        """

        with self._lock:
            if task_id not in self.task_map:
                raise Exception(f"Cancel failed for task {task_id}. Does not exist.")

            task = self.task_map[task_id]
            if task.status not in [TaskStatus.PENDING, TaskStatus.SCHEDULED]:
                raise Exception(f"Task {task_id} cannot be cancelled. Status {task.status}.")

            task.status = TaskStatus.CANCELLED
            

    def start_task(self, task_id: str) -> bool:
        """
        Moves a dispatched task to EXECUTING. Returns False if the task was
        cancelled after it was dispatched (while sitting in the queue): the
        worker should skip it. The task is cleaned up from the task map.
        """

        with self._lock:

            if task_id not in self.task_map:
                raise Exception(f"Start Task Failed. Task {task_id} does not exist")

            task = self.task_map[task_id]

            if task.status == TaskStatus.CANCELLED:
                del self.task_map[task_id]
                return False

            if task.status != TaskStatus.SCHEDULED:
                raise Exception(f"Start Task Failed. Task {task_id} not yet scheduled")

            task.status = TaskStatus.EXECUTING
            return True


    def finish_task(self, task_id: str, status: TaskStatus):

        if status not in [TaskStatus.SUCCESS, TaskStatus.FAILED]:
            raise Exception(f"Finish task invalid status {status}")

        with self._lock:
        
            if task_id not in self.task_map:
                raise Exception(f"Finish Task Failed. Task {task_id} does not exist")

            task = self.task_map[task_id]

            if task.status != TaskStatus.EXECUTING:
                raise Exception(f"Finish Task Failed. Task {task_id} not executed")

            task.status = status

    def wait_for_tasks(self):

        with self._lock:

            while True:
                while not self.heap:
                    self._condition_var.wait()

                scheduled_tasks = []
                now = self._clock.monotonic()

                while self.heap and self.heap[0][0] <= now:
                    _, _, task_id = heapq.heappop(self.heap)

                    task = self.task_map.get(task_id)

                    if task and task.status == TaskStatus.CANCELLED:
                        del self.task_map[task_id]
                        # Cancelling one occurrence skips just that run; the
                        # recurrence continues unless cancelRecurrence was called
                        self._schedule_next_occurrence(task)
                    elif task and task.status == TaskStatus.PENDING:
                        task.status = TaskStatus.SCHEDULED
                        scheduled_tasks.append(task)
                        self._schedule_next_occurrence(task)

                if scheduled_tasks:
                    return scheduled_tasks

                if not self.heap:
                    # Only cancelled tasks were due; go back to waiting for new ones
                    continue

                next_run_at = self.heap[0][0]
                self._condition_var.wait(timeout = next_run_at - now)

    def _schedule_next_occurrence(self, task: ScheduledTask):
        """
        Fixed-rate recurrence: queue the next run as soon as the current one is
        dispatched, so the cadence does not drift with execution time.
        Caller must hold the lock.
        """

        recurrence = self.recurrences.get(task.recurrence_id)
        if recurrence and not recurrence.cancelled:
            self.schedule(recurrence.getNextTask())


                

            

                
                



