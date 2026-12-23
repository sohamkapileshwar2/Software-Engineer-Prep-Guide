from abc import ABC, abstractmethod

from log_message import LogMessage

class LogFormatter(ABC):

    @abstractmethod
    def format(self, log: LogMessage) -> str:
        pass

class PrettyPrintFormatter(LogFormatter):

    def __init__(self) -> None:
        super().__init__()

    def format(self, log: LogMessage) -> str:
        lines = [f"Log: {log.message}", f"Timestamp: {log.timestamp}"]

        for k, v in log.tags.items():
            lines.append(f"    {k}: {v}")

        return "\n".join(lines)
