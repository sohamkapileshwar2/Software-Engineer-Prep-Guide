"""Click workers: `python -m app.workers.click_worker`."""

import logging
import signal
import threading
import time
from collections.abc import Callable
from typing import Protocol

from confluent_kafka import Consumer, KafkaException

from app.config import WorkerSettings, load_cassandra_settings, load_worker_settings
from app.repositories.cassandra_click_repository import CassandraClickRepository
from app.repositories.cassandra_session import close_session, open_session
from app.workers.click_aggregator import ClickAggregator, FlushFailed

logger = logging.getLogger("click_worker")

MAX_MESSAGES_PER_POLL = 1000
POLL_TIMEOUT_SECONDS = 1.0
PAUSE_AFTER_ERROR_SECONDS = 1.0


class ClickConsumer(Protocol):
    def consume(self, num_messages: int, timeout: float) -> list: ...

    def commit(self, asynchronous: bool) -> object: ...

    def close(self) -> None: ...


class ClickWorker:
    def __init__(
        self,
        consumer: ClickConsumer,
        aggregator: ClickAggregator,
        heartbeat_seconds: float,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._consumer = consumer
        self._aggregator = aggregator
        self._heartbeat_seconds = heartbeat_seconds
        self._clock = clock
        self._last_heartbeat: float | None = None

    def run(self, stop: threading.Event) -> None:
        while not stop.is_set():
            try:
                self.step()
            except Exception:
                logger.exception("step failed")
                stop.wait(PAUSE_AFTER_ERROR_SECONDS)

    def step(self) -> None:
        """Read some messages, flush the batch when it is due, then commit."""
        self._heartbeat()
        for message in self._consumer.consume(MAX_MESSAGES_PER_POLL, POLL_TIMEOUT_SECONDS):
            if message.error():
                logger.warning("Consumer error: %s", message.error())
                continue
            self._aggregator.add(message.value())
        if not self._aggregator.should_flush():
            return
        try:
            self._aggregator.flush()
        except FlushFailed as error:
            # Offsets stay uncommitted, and the next step tries the failures again.
            logger.warning("Flush failed, will retry: %s", error)
            return
        # Every message read so far is now counted, so committing the position is safe.
        self._consumer.commit(asynchronous=False)

    def _heartbeat(self) -> None:
        now = self._clock()
        if self._last_heartbeat is None or now - self._last_heartbeat >= self._heartbeat_seconds:
            self._last_heartbeat = now
            logger.info("heartbeat")


def make_consumer(settings: WorkerSettings, aggregator: ClickAggregator) -> Consumer:
    consumer = Consumer(
        {
            "bootstrap.servers": settings.kafka_bootstrap_servers,
            "group.id": settings.consumer_group,
            "enable.auto.commit": False,
            "auto.offset.reset": "earliest",
            "allow.auto.create.topics": True,
        }
    )
    # Uncounted messages of a taken-away partition are delivered again to its new owner.
    consumer.subscribe([settings.click_topic], on_revoke=lambda *_: aggregator.reset())
    return consumer


def run_worker(settings: WorkerSettings, repository: CassandraClickRepository, stop: threading.Event) -> None:
    """Runs until `stop` is set. Each worker has its own consumer and aggregator."""
    aggregator = ClickAggregator(
        repository,
        max_messages=settings.batch_max_messages,
        flush_seconds=settings.batch_flush_seconds,
    )
    consumer = make_consumer(settings, aggregator)
    try:
        ClickWorker(consumer, aggregator, settings.heartbeat_seconds).run(stop)
    finally:
        try:
            consumer.close()
        except KafkaException:
            logger.exception("Closing the consumer failed")


def main() -> None:
    settings = load_worker_settings()
    # The thread name is the worker ID, so every worker log line carries it.
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s [%(threadName)s] %(message)s")
    stop = threading.Event()
    for signal_number in (signal.SIGINT, signal.SIGTERM):
        signal.signal(signal_number, lambda *_: stop.set())

    cassandra = load_cassandra_settings()
    session = open_session(cassandra.cassandra_hosts)
    try:
        session.set_keyspace(cassandra.cassandra_keyspace)
        repository = CassandraClickRepository(session)
        workers = [
            threading.Thread(target=run_worker, args=(settings, repository, stop), name=f"worker-{n}")
            for n in range(1, settings.num_workers + 1)
        ]
        for worker in workers:
            worker.start()
        for worker in workers:
            worker.join()
    finally:
        close_session(session)


if __name__ == "__main__":
    main()
