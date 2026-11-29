"""Click workers: `python -m app.workers.click_worker`."""

import logging
import signal
import threading
from collections.abc import Callable

from app.config import load_worker_settings

logger = logging.getLogger("click_worker")


def heartbeat() -> None:
    logger.info("heartbeat")


def work(task: Callable[[], None], interval_seconds: float, stop: threading.Event) -> None:
    while not stop.is_set():
        try:
            task()
        except Exception:
            logger.exception("task failed")
        stop.wait(interval_seconds)


def main() -> None:
    settings = load_worker_settings()
    # The thread name is the worker ID, so every worker log line carries it.
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s [%(threadName)s] %(message)s")
    stop = threading.Event()
    for signal_number in (signal.SIGINT, signal.SIGTERM):
        signal.signal(signal_number, lambda *_: stop.set())

    workers = [
        threading.Thread(target=work, args=(heartbeat, settings.heartbeat_seconds, stop), name=f"worker-{n}")
        for n in range(1, settings.num_workers + 1)
    ]
    for worker in workers:
        worker.start()
    for worker in workers:
        worker.join()


if __name__ == "__main__":
    main()
