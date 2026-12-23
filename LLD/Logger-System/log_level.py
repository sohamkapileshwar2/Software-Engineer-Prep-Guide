from enum import Enum

class LogLevel(Enum):
    DEBUG = 0
    INFO = 1
    WARNING = 2
    ERROR = 3
    FATAL = 4


# Using the relative ordering of the values:
# Plain Enum does not support <, >, <= or >=, so compare the `.value` ints.
#
#   class Logger:
#       def __init__(self, min_level: LogLevel):
#           self.min_level = min_level
#
#       def log(self, level: LogLevel, message: str):
#           # Skip anything below the configured threshold
#           if level.value < self.min_level.value:
#               return
#           print(f"[{level.name}] {message}")
#
#   logger = Logger(LogLevel.WARNING)
#   logger.log(LogLevel.INFO, "ignored")      # 1 < 2 -> dropped
#   logger.log(LogLevel.ERROR, "printed")     # 3 >= 2 -> printed
#
# Alternative: use IntEnum (from enum import IntEnum) so members compare
# directly: `if level < self.min_level: return`


