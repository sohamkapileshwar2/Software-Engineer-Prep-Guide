# About the system

This is an event scheduler service which is responsible for scheduling/cancelling tasks from concurrent clients. It is also responsible for running the tasks on scheduled times.

# Requirements

- Multiple concurrent threads can schedule tasks
- Tasks are picked up on their scheduled times and executed. Multiple worker threads swarm on different tasks
- Task: Scheduled time, One time or periodic, executable
- Cancelling a scheduled task should be allowed. (Edge case handling for a worker picking that same task)
- Each task should be executed only once. Failures are logged. Scheduler should not crash

# Basic Design

- One Task Service (Monitor Object) keeps the state and the lock that guards that full state. Exposes methods like - schedule_task, cancel_task, pop_task, try_start_task, finish_task
- Tasks are stored in a min_heap to allow insert and get next task in log N time
- Task map maps each task ID to its object reference
- Multiple concurrent threads can schedule and cancel tasks. Lock is acquired internally
- A background thread would pop tasks from the min heap and mark them as scheduled and add them to a producer consumer queue
- The background thread would use a condition variable and wait until the next task due time. A schedule before that would notify the same condition variable and wake up the background thread.
- Worker threads would act as consumers and would pick tasks from the queue and call try_start_task under the same lock to try and execute the task.
- Future tasks that are cancelled wont be removed from heap until scheduler picks them up. Scheduler would then remove them from the task map.
- Scheduled tasks that are cancelled would get cleaned up the worker. Finishing a task would also clean it up form the task map.
- For recurring task, scheduler adds the next occurence to the min_heap. 

# Entities

## TaskService

- heap (min heap of tasks)
- lock (shared lock on all task operations to avoid concurrent updates on task interleave. Also used by the condition variable)
- taskMap (taskID => task object)
- scheduleTask() : Acquires lock and add a task to the heap. Once added it will notify the condition variable
- cancelTask() : Acquires the lock, cancels the task if its in PENDING, SCHEDULED
- startDispatcher() : Starts the loop for the dispatcher thread. The loop acquires the lock. Checks top of min heap for a task. If task time > now then the condition variable will wait for the timeout and release the lock at the same time. If task can be picked then it will pop from the heap (release the lock) and the push to producer consumer queue and mark it as scheduled. And then next iteration of the loop will start. So every iteration picks at max one task at a time.
- try_task_start() : Acquires lock and changes task state to EXECUTING
- try_finish_task(): Acquires lock and changes task state to FINISHED

## Task Interface

- id
- scheduled_at (Monotonic time)
- reference_id (Optional - None for a one time ScheduledTask, Id of the RecurringTask for a recurring Scheduled task)

### ScheduledTask(Task)

### RecurringTask(Task)

- interval (seconds after which it should recur)
- epoch (initially zero)
- getNextOccurence()


## Queue

Producer-Consumer Thread Safe Queue

- queue : Deque
- capacity : int
- not_full : Condition variable that makes producer thread wait if queue is full
- not_empty : Condition variable that makes consumer thread wait if queue is empty
- put() : Acquires lock, checks condition and adds to the queue
- get() : Acquires lock, checks condition and pops from the queue
- _start_workers() : Starts consumer threads in a loop which get and execute a task and mark them finished


