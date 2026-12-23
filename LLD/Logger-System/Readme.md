# Logger System (Low Level Design)

A small, extensible, thread-safe logging library in Python. This document explains the requirements, the design, why each piece exists, and the trade-offs, so it can double as interview revision material.

---

## 1. Problem statement and requirements

Design a logging library that application code can call like `logger.log(level, message, tags)`.

**Functional requirements**
- Support severity levels: `DEBUG < INFO < WARNING < ERROR < FATAL`.
- A logger has a minimum level. Messages below it are dropped.
- A log can carry structured key/value **tags** (e.g. `{"user": "soham", "request_id": 101}`).
- A logger can send each log to **one or more destinations** (console, file, and later DB, network, etc.).
- How a log looks as text must be **configurable** and independent of where it goes.
- The level can be changed at runtime.

**Non-functional requirements**
- **Thread-safe**: concurrent callers must not produce garbled or interleaved output.
- **Extensible**: adding a new destination or a new format must not require editing existing classes.
- **Simple to construct**: a readable way to configure a logger.

---

## 2. High level design

The system is a pipeline. A call enters at `Logger`, is filtered by level, wrapped into a `LogMessage`, and is handed to every `LogAppender`. Each appender asks its `LogFormatter` to turn the message into text and then writes it to its destination.

```
                      LoggerConfig  (Builder)
                           │ build()
                           ▼
 caller ──log(level,msg,tags)──►  Logger
                                    │ 1. level < min_level ?  → drop
                                    │ 2. create LogMessage (level, msg, timestamp, tags)
                                    │ 3. for each appender → appendLog(logMessage)
                                    ▼
              ┌─────────────────────┴─────────────────────┐
              ▼                                           ▼
        ConsoleAppender                              FileAppender
              │ formatter.format(log)                     │ formatter.format(log)
              │ lock → print                              │ lock → append to file
              ▼                                           ▼
           stdout                                     file on disk
```

### Responsibilities (one class, one job)

| Class | Responsibility |
|---|---|
| `LogLevel` | Enum of severities with a numeric order. |
| `LogMessage` | Plain data object: level, message, timestamp, tags. |
| `Logger` | Entry point. Holds min level and appenders. Filters by level, builds `LogMessage`, fans out to appenders. |
| `LogAppender` (abstract) | Contract for a destination: `appendLog(log)`. Holds a formatter. |
| `ConsoleAppender`, `FileAppender` | Concrete destinations. Own their own write lock. |
| `LogFormatter` (abstract) | Contract for turning a `LogMessage` into a `str`. |
| `PrettyPrintFormatter` | Concrete multi-line format. |
| `LoggerConfig` | Builder that assembles a `Logger` with a fluent API. |

### Class diagram

```mermaid
classDiagram
    class LogLevel {
        <<enumeration>>
        DEBUG = 0
        INFO = 1
        WARNING = 2
        ERROR = 3
        FATAL = 4
    }
    class LogMessage {
        +level: LogLevel
        +message: str
        +timestamp: float
        +tags: Dict
    }
    class Logger {
        +level: LogLevel
        +appenders: List~LogAppender~
        +add_appender(appender)
        +set_level(level)
        +log(level, message, tags)
    }
    class LogAppender {
        <<abstract>>
        +formatter: LogFormatter
        +appendLog(log)*
    }
    class ConsoleAppender
    class FileAppender {
        +file_path: str
    }
    class LogFormatter {
        <<abstract>>
        +format(log) str*
    }
    class PrettyPrintFormatter
    class LoggerConfig {
        +min_level: LogLevel
        +appenders: List
        +set_level(level) LoggerConfig
        +set_appender(appender) LoggerConfig
        +build() Logger
    }

    LogAppender <|-- ConsoleAppender
    LogAppender <|-- FileAppender
    LogFormatter <|-- PrettyPrintFormatter
    Logger o-- LogAppender : fans out to many
    LogAppender --> LogFormatter : has a
    Logger ..> LogMessage : creates
    LogAppender ..> LogMessage : consumes
    LogFormatter ..> LogMessage : consumes
    LoggerConfig ..> Logger : builds
    LogMessage --> LogLevel
```

---

## 3. Design patterns used and why

| Pattern | Where | Why |
|---|---|---|
| **Strategy** | `LogAppender` and `LogFormatter` hierarchies | "Where to write" and "how to render" are interchangeable behaviours. `Logger` depends only on the abstraction, so a new destination or format is a new class, not an edit. (Open/Closed Principle.) |
| **Builder** | `LoggerConfig` | A logger needs a level plus any number of appenders. A fluent builder reads clearly and keeps `Logger`'s constructor small. |
| **Composition over inheritance** | Appender *has a* formatter | Any appender combines with any formatter. Inheritance would force a class per combination (`JsonFileAppender`, `PrettyConsoleAppender`, ...). |
| **Fan-out (simplified Observer)** | `Logger` to its appenders | One event is delivered to many independent sinks. It is simpler than full Observer because there is no unsubscribe or event types. |

SOLID mapping: **S** each class has one job. **O** extend by adding subclasses. **L** any `LogAppender` or `LogFormatter` is substitutable. **D** `Logger` depends on `LogAppender`, not on concrete appenders.

---

## 4. Component walkthrough

### 4.1 `LogLevel`: use the numeric order

```python
class LogLevel(Enum):
    DEBUG = 0
    INFO = 1
    WARNING = 2
    ERROR = 3
    FATAL = 4
```

Levels are explicitly numbered so severity can be compared. A plain `Enum` does **not** support `<`/`>`, so the code compares `.value`:

```python
if level.value < self.level.value:
    return          # below threshold, drop
```

Alternative: `IntEnum`, which allows `level < self.level` directly. The trade-off is that members then also behave like ints (`LogLevel.INFO == 1` is `True`), which can hide bugs.

### 4.2 `LogMessage`: a dumb data carrier

```python
class LogMessage:
    def __init__(self, level, message, timestamp, tags): ...
```

It holds data only and has no formatting or I/O. That is why the formatter and appenders can be swapped freely: they all speak this one type. The timestamp is captured **once** in `Logger.log`, so every appender sees the same time for the same event.

### 4.3 `Logger`: filter, build, fan out

```python
def log(self, level, message, tags):
    if level.value < self.level.value:
        return                                   # 1. filter early (cheap)
    timestamp = time.monotonic()
    log_message = LogMessage(level, message, timestamp, tags)   # 2. build once
    for appender in self.appenders:              # 3. deliver to every sink
        appender.appendLog(log_message)
```

Filtering happens **before** any object is created or any I/O is done, so dropped logs cost almost nothing. The message is built once and shared across appenders.

### 4.4 `LogAppender`: the destination abstraction

```python
class LogAppender(ABC):
    def __init__(self, formatter: LogFormatter):
        self.formatter = formatter

    @abstractmethod
    def appendLog(self, log: LogMessage): ...
```

The formatter is injected through the constructor (dependency injection). The base class stores it, and every concrete appender uses it the same way.

**FileAppender**

```python
def appendLog(self, log):
    line = self.formatter.format(log)        # format OUTSIDE the lock
    with self._write_lock:
        with open(self.file_path, "a", encoding="utf-8") as f:
            f.write(line)
            f.write('\n')
```

- `"a"` mode creates the file if missing and always appends at the end.
- The lock is held only for the write, not for formatting, which keeps the critical section small.

**ConsoleAppender**

```python
def appendLog(self, log):
    line = self.formatter.format(log)
    with self._write_lock:
        print(line)
```

### 4.5 `LogFormatter`: the rendering abstraction

```python
class LogFormatter(ABC):
    @abstractmethod
    def format(self, log: LogMessage) -> str: ...
```

`PrettyPrintFormatter` produces:

```
Log: debug message
Timestamp: 288500.214465811
    user: soham
    request_id: 101
```

Tags are printed one per line, indented four spaces. A `JsonFormatter` or a single-line formatter would just be another subclass.

### 4.6 `LoggerConfig`: the builder

```python
logger = (
    LoggerConfig()
    .set_level(LogLevel.DEBUG)
    .set_appender(ConsoleAppender(formatter))
    .set_appender(FileAppender("app.log", formatter))
    .build()
)
```

Each setter returns `self`, which allows chaining. `build()` creates the `Logger` and registers all appenders. The default level is `DEBUG`.

---

## 5. Concurrency design

**Problem:** several threads call `logger.log(...)` at once. Without protection, two threads writing to the same file or stdout can interleave their output mid-entry (a multi-line log makes this very visible).

**Solution:** each appender owns a `threading.Lock`, and the write (and only the write) happens inside `with self._write_lock:`.

Why this granularity:
- **Lock per appender, not one global lock.** Console and file writes do not block each other.
- **Format outside the lock.** Formatting is pure CPU work on an immutable-in-practice message, so it can run in parallel. Only the shared resource (file handle / stdout) is serialised.
- A whole multi-line entry is written inside one lock acquisition, so entries are never split.

---

## 6. End to end flow (example)

```python
formatter = PrettyPrintFormatter()
logger = (LoggerConfig()
          .set_level(LogLevel.WARNING)
          .set_appender(ConsoleAppender(formatter))
          .build())

logger.log(LogLevel.INFO, "ignored", {})                 # 1 < 2 -> dropped, nothing happens
logger.log(LogLevel.ERROR, "db down", {"code": 500})     # 3 >= 2 -> delivered
```

For the `ERROR` call: `Logger.log` passes the filter, builds a `LogMessage`, calls `ConsoleAppender.appendLog`, which calls `PrettyPrintFormatter.format`, takes the console lock, and prints.

`main.py` contains runnable checks for: console output with tags, level filtering, runtime level change, file output, multiple appenders, builder with a high minimum level, and 10 concurrent threads.

---

## 7. How to extend

| Want | Do |
|---|---|
| New destination (DB, HTTP, Kafka) | Subclass `LogAppender`, implement `appendLog`. No other file changes. |
| New format (JSON, one-liner, colored) | Subclass `LogFormatter`, implement `format`. |
| Per-appender minimum level (e.g. file gets everything, console only errors) | Add a `level` field to `LogAppender` and check it in `Logger.log` before calling `appendLog`. |
| Convenience methods | Add `logger.info(msg, tags)` etc. that call `log(LogLevel.INFO, ...)`. |

Example of a new formatter:

```python
class JsonFormatter(LogFormatter):
    def format(self, log: LogMessage) -> str:
        return json.dumps({
            "level": log.level.name,
            "message": log.message,
            "timestamp": log.timestamp,
            "tags": log.tags,
        })
```

---

## 8. Known limitations and trade-offs (good interview follow-ups)

Being able to name these shows depth.

1. **Synchronous logging.** `log()` blocks the caller until every appender finishes writing. For production: put `LogMessage`s on a thread-safe queue and let a background worker thread drain it to the appenders (producer/consumer), so callers never wait on disk I/O.
2. **File opened on every write.** Simple and safe, but slow under heavy load. Better: open once in `__init__`, keep the handle, flush after each write (or batch), and expose `close()`.
3. **Per-instance locks.** Two `FileAppender`s pointing at the **same path** have different locks and can interleave. A shared registry of locks keyed by path, or one appender instance per path, fixes this.
4. **`set_level` is not synchronised.** It is a single attribute assignment, which is atomic in CPython, so it is benign here, but it is worth mentioning.
5. **Level is not shown in the output.** `PrettyPrintFormatter` prints the message, timestamp and tags only. Adding `[{log.level.name}]` is a one-line change.
6. **`time.monotonic()` is not wall-clock time.** It is good for measuring durations but not for human-readable dates. Use `time.time()` (or `datetime.now()`) for real timestamps.
7. **No error handling in appenders.** A failing file write raises into the caller. A real logger would catch, fall back (for example to stderr), and never crash the application.
8. **Tags dict is shared by reference.** All appenders see the same dict, and the caller could mutate it after the call. Copy it in `LogMessage` if that matters.
9. **No log rotation**, no log-by-name hierarchy, and no singleton or global registry (Python's `logging` module has all of these).

---

## 9. Quick revision cheat sheet

- **Core idea:** `Logger` filters by level, builds one `LogMessage`, and fans out to many `LogAppender`s; each appender uses an injected `LogFormatter`.
- **Patterns:** Strategy (appender and formatter), Builder (`LoggerConfig`), Composition (appender has a formatter).
- **Thread safety:** one lock per appender, format outside the lock, write inside it.
- **Level compare:** numeric enum values; plain `Enum` needs `.value`, `IntEnum` compares directly.
- **Open/Closed:** new sink or format means a new subclass, with zero edits to existing classes.
- **Top improvement to mention:** asynchronous logging with a queue and a worker thread.

---

## 10. Project layout

```
Logger-System/
├── log_level.py       # LogLevel enum
├── log_message.py     # LogMessage data object
├── log_formatter.py   # LogFormatter (abstract), PrettyPrintFormatter
├── log_appender.py    # LogAppender (abstract), ConsoleAppender, FileAppender
├── logger.py          # Logger (filter + fan-out)
├── logger_config.py   # LoggerConfig (builder)
├── main.py            # runnable test script
└── Readme.md
```

Run the demo with `python3 main.py` from inside `Logger-System/`.
