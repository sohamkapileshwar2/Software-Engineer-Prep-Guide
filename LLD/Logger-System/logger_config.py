from logger import Logger
from log_level import LogLevel
from log_appender import LogAppender

class LoggerConfig:

    def __init__(self) -> None:
        self.min_level = LogLevel.DEBUG
        self.appenders = []

    def set_level(self, level: LogLevel):
        self.min_level = level
        return self

    def set_appender(self, appender: LogAppender):
        self.appenders.append(appender)
        return self

    def build(self) -> Logger:
        logger = Logger(self.min_level)
        for appender in self.appenders:
            logger.add_appender(appender)

        return logger
