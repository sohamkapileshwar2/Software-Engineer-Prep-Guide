import logging
import threading
from typing import Protocol

from confluent_kafka import KafkaException, Producer

from app.domain.click_event import encode_click

logger = logging.getLogger(__name__)


class EventPublisher(Protocol):
    def publish_click(self, url_id: int) -> None:
        """Queue a click event without waiting. Raises when the event is dropped."""
        ...


class KafkaEventPublisher:
    """Expects a producer whose buffer is bounded (queue.buffering.max.messages)."""

    def __init__(self, producer: Producer, topic: str) -> None:
        self._producer = producer
        self._topic = topic
        self._lock = threading.Lock()
        self._dropped = 0

    @property
    def dropped_count(self) -> int:
        return self._dropped

    def publish_click(self, url_id: int) -> None:
        # No key, so clicks spread over all partitions.
        try:
            self._producer.produce(self._topic, encode_click(url_id), on_delivery=self._delivered)
        except (BufferError, KafkaException) as error:
            self._drop(url_id, error)
            raise
        # Serves delivery reports and frees buffer space. Never blocks.
        self._producer.poll(0)

    def close(self, timeout_seconds: float = 2.0) -> None:
        self._producer.flush(timeout_seconds)

    def _delivered(self, error, message) -> None:
        if error is not None:
            self._drop(None, error)

    def _drop(self, url_id: int | None, error: object) -> None:
        with self._lock:
            self._dropped += 1
            dropped = self._dropped
        logger.warning("Dropped a click event for URL %s (%d dropped in total): %r", url_id, dropped, error)
