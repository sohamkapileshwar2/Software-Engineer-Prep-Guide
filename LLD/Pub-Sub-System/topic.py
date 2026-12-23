import threading

from subscriber import SubscriberInterface
from message import Message
from dispatcher import MessageDispatcher

class Topic:

    def __init__(self, name: str, dispatcher: MessageDispatcher) -> None:
        self.name = name
        self.subscribers = []
        self.dispatcher = dispatcher
        self._write_lock = threading.Lock()

    def addSubscriber(self, subscriber: SubscriberInterface):
        with self._write_lock:
            if subscriber in self.subscribers:
                return
            new_list = self.subscribers[:]
            new_list.append(subscriber)
            self.subscribers = new_list # Swap subscribers in one atomic operation

    def removeSubscriber(self, subscriber: SubscriberInterface):
        with self._write_lock:
            if subscriber not in self.subscribers:
                return
            new_list = self.subscribers[:]
            new_list.remove(subscriber)
            self.subscribers = new_list # Swap subscribers in one atomic operation
            
    def broadcast(self, message: Message):
        snapshot = self.subscribers
        for subscriber in snapshot:
            self.dispatcher.dispatch(message, subscriber)

