import logging
from concurrent.futures import ThreadPoolExecutor, Future

from message import Message
from subscriber import SubscriberInterface

logger = logging.getLogger("dispatch_logger")

class MessageDispatcher:
    def __init__(self, workers: int) -> None:
        self.threadPool = ThreadPoolExecutor(max_workers=workers)

    def dispatch(self, message: Message, subscriber: SubscriberInterface):
        future = self.threadPool.submit(subscriber.onMessage, message)

        future.add_done_callback(
            lambda f: self._handleResult(f, message, subscriber)
          )
        return future

    def _handleResult(self, future: Future, message: Message, subscriber: SubscriberInterface) -> None:
        if future.cancelled():
            return
        exc = future.exception()  # None if success; safe in done callback
        if exc is not None:
            logger.error(
                "Subscriber %s failed on message %s", subscriber, message, exc_info=exc
            )
            # retry / dead-letter queue / unsubscribe hook here

    def shutdown(self, wait: bool = True) -> None:
        self.threadPool.shutdown(wait=wait)
