from typing import Dict, Any
from log_level import LogLevel

class LogMessage:

    def __init__(self, level: LogLevel, message: str, timestamp: float, tags: Dict[str, Any]) -> None:
        self.level = level
        self.message = message
        self.tags = tags
        self.timestamp = timestamp

    