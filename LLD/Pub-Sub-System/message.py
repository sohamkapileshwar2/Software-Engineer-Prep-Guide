from typing import Dict, Any

class Message:

    def __init__(self, message: str, payload: Dict[str, Any], timestamp: float) -> None:
        self.message = message
        self.payload = payload
        self.timestamp = timestamp
