import threading
from typing import Dict

from topic import Topic
from dispatcher import MessageDispatcher
from subscriber import SubscriberInterface
from message import Message

class PubSubSystem:

    def __init__(self, workers: int = 5) -> None:
        self.topics: Dict[str, Topic] = {}
        self._topic_write_lock = threading.Lock()
        self.dispatcher = MessageDispatcher(workers)

    def addTopic(self, topic_name: str):
        with self._topic_write_lock:
            # do not overwrite: would silently drop existing subscribers
            if topic_name not in self.topics:
                self.topics[topic_name] = Topic(topic_name, self.dispatcher)

    def removeTopic(self, topic_name: str):
        with self._topic_write_lock:
            self.topics.pop(topic_name, None)

    def _getTopic(self, topic_name: str) -> Topic:
        topic = self.topics.get(topic_name)
        if topic is None:
            raise ValueError(f"Topic '{topic_name}' does not exist")
        return topic

    def addSubscriber(self, topic_name: str, subscriber: SubscriberInterface):
        self._getTopic(topic_name).addSubscriber(subscriber)

    def removeSubscriber(self, topic_name: str, subscriber: SubscriberInterface):
        self._getTopic(topic_name).removeSubscriber(subscriber)

    def publish(self, topic_name: str, message: Message):
        self._getTopic(topic_name).broadcast(message)

    def shutdown(self, wait: bool = True) -> None:
        self.dispatcher.shutdown(wait=wait)
