import threading
from abc import ABC, abstractmethod

from log_message import LogMessage
from log_formatter import LogFormatter

class LogAppender(ABC):

    def __init__(self, formatter: LogFormatter) -> None:
        self.formatter = formatter

    @abstractmethod
    def appendLog(self, log: LogMessage):
        pass


class FileAppender(LogAppender):

    def __init__(self, file_path: str, formatter: LogFormatter) -> None:
        super().__init__(formatter)
        self.file_path = file_path
        self._write_lock = threading.Lock()

    def appendLog(self, log: LogMessage):
        line = self.formatter.format(log)

        # Lock serializes writers so lines from different threads never interleave.
        # "a" mode creates the file if missing and always writes at the end.
        with self._write_lock:
            with open(self.file_path, "a", encoding="utf-8") as f:
                f.write(line)
                f.write('\n')

class ConsoleAppender(LogAppender):

    def __init__(self, formatter: LogFormatter) -> None:
        super().__init__(formatter)
        self._write_lock = threading.Lock()

    def appendLog(self, log: LogMessage):
        line = self.formatter.format(log)

        with self._write_lock:
            print(line)
