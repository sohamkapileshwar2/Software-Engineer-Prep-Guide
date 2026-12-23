from abc import ABC, abstractmethod

from message import Message

class SubscriberInterface(ABC):

    @abstractmethod
    def onMessage(self, message: Message):
        pass

class ConsoleSubscriber(SubscriberInterface):

    def __init__(self) -> None:
        super().__init__()

    def onMessage(self, message: Message):
        print(f"Console Subscriber Received Message: {message.message} with payload {message.payload}")

class WebHookSubscriber(SubscriberInterface):

    def __init__(self) -> None:
        super().__init__()

    def onMessage(self, message: Message):
        print(f"Webhook Subscriber Received Message: {message.message} with payload {message.payload}")