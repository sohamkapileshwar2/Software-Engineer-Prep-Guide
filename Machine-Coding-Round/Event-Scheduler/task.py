import uuid
from enum import Enum

class TaskStatus(Enum):
    PENDING = "PENDING"
    SCHEDULED = "SCHEDULED"
    EXECUTING = "EXECUTING"
    SUCCESS = "SUCCESS"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"

class ScheduledTask:

    def __init__(self, id, run_at, executable, recurrence_id=None):
        self.id = id
        self.run_at = run_at
        self.executable = executable
        self.status = TaskStatus.PENDING
        self.recurrence_id = recurrence_id


class RecurringDefinition:

    def __init__(self, start_at, interval, executable):
        self.id = uuid.uuid1()
        self.interval = interval
        self.next_run_at = start_at
        self.current_task_id = None
        self.executable = executable
        self.cancelled = False

    def getNextTask(self) -> ScheduledTask:

        if self.cancelled:
            raise Exception("Cancelled Recurring task")

        task = ScheduledTask(uuid.uuid1(), self.next_run_at, self.executable, recurrence_id=self.id)
        self.next_run_at += self.interval
        self.current_task_id = task.id

        return task
