import time
from typing import Dict, Any

from pub_sub_system import PubSubSystem
from message import Message

class Publisher:

    def __init__(self, pub_sub_broker: PubSubSystem) -> None:
        self.pub_sub_broker = pub_sub_broker

    def publish(self, topic: str, message_name: str, payload: Dict[str, Any]):
        message = Message(message_name, payload, time.monotonic())
        self.pub_sub_broker.publish(topic, message)

        