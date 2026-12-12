Event Scheduler

"Our agents constantly need things to happen later. An agent wants to retry a failed tool call in 30 seconds. The deployment service wants to check an app's health every 10 seconds. The sandbox manager wants to expire a sandbox lease 15 minutes from now if nobody renews it.

Build a scheduler that lets callers schedule tasks to run at a future time, either once or repeatedly, and lets them cancel tasks they no longer need. Tasks should run on time, and they're executed by a pool of worker threads. Many parts of the system will be scheduling and cancelling tasks concurrently.

You have about 60 minutes. Write working code in your language of choice. Questions before you start?"