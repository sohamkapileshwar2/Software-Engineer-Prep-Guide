import time
from typing import Dict, Any

from log_message import LogMessage
from log_level import LogLevel
from log_appender import LogAppender

class Logger:

    def __init__(self, level: LogLevel) -> None:
        self.level = level
        self.appenders = []

    def add_appender(self, appender: LogAppender):
        self.appenders.append(appender)

    def set_level(self, level: LogLevel):
        self.level = level

    def log(self, level: LogLevel, message: str, tags: Dict[str, Any]):

        if level.value < self.level.value:
            return
        
        timestamp = time.monotonic()
        log_message = LogMessage(level, message, timestamp, tags)

        for appender in self.appenders:
            appender.appendLog(log_message)

