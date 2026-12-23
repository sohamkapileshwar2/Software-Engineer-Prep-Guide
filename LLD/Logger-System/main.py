import threading

from log_level import LogLevel
from log_formatter import PrettyPrintFormatter
from log_appender import ConsoleAppender, FileAppender
from logger_config import LoggerConfig

if __name__ == "__main__":
    print("Starting Logger System")

    formatter = PrettyPrintFormatter()

    print("\n--- Test 1: ConsoleAppender with tags (level DEBUG, everything prints) ---")
    logger = (
        LoggerConfig()
        .set_level(LogLevel.DEBUG)
        .set_appender(ConsoleAppender(formatter))
        .build()
    )
    logger.log(LogLevel.DEBUG, "debug message", {"user": "soham", "request_id": 101})
    logger.log(LogLevel.INFO, "info message", {})
    logger.log(LogLevel.WARNING, "warning message", {"disk": "90%"})
    logger.log(LogLevel.ERROR, "error message", {"code": 500})
    logger.log(LogLevel.FATAL, "fatal message", {"service": "db"})

    print("\n--- Test 2: Level filtering (min level WARNING, DEBUG/INFO must NOT print) ---")
    logger.set_level(LogLevel.WARNING)
    logger.log(LogLevel.DEBUG, "SHOULD NOT PRINT (debug)", {})
    logger.log(LogLevel.INFO, "SHOULD NOT PRINT (info)", {})
    logger.log(LogLevel.WARNING, "should print (warning)", {})
    logger.log(LogLevel.ERROR, "should print (error)", {})

    print("\n--- Test 3: Changing level at runtime back to DEBUG ---")
    logger.set_level(LogLevel.DEBUG)
    logger.log(LogLevel.DEBUG, "debug prints again", {})

    print("\n--- Test 4: FileAppender (writes to test_logs.txt, check the file afterwards) ---")
    file_logger = (
        LoggerConfig()
        .set_level(LogLevel.INFO)
        .set_appender(FileAppender("test_logs.txt", formatter))
        .build()
    )
    file_logger.log(LogLevel.INFO, "written to file", {"source": "file_logger"})
    file_logger.log(LogLevel.DEBUG, "SHOULD NOT be in file (below INFO)", {})
    file_logger.log(LogLevel.ERROR, "error written to file", {"code": 404})
    print("Done writing, open test_logs.txt to verify")

    print("\n--- Test 5: Multiple appenders on one logger (console + file) ---")
    multi_logger = (
        LoggerConfig()
        .set_level(LogLevel.DEBUG)
        .set_appender(ConsoleAppender(formatter))
        .set_appender(FileAppender("test_logs_multi.txt", formatter))
        .build()
    )
    multi_logger.log(LogLevel.INFO, "goes to console AND test_logs_multi.txt", {"appenders": 2})

    print("\n--- Test 6: Builder with high min level (ERROR), INFO must NOT print ---")
    error_logger = (
        LoggerConfig()
        .set_level(LogLevel.ERROR)
        .set_appender(ConsoleAppender(formatter))
        .build()
    )
    error_logger.log(LogLevel.INFO, "SHOULD NOT PRINT (below ERROR)", {})
    error_logger.log(LogLevel.ERROR, "builder logger error prints", {"built_by": "LoggerConfig"})

    print("\n--- Test 7: Thread safety (10 threads writing to console + test_logs_threads.txt) ---")
    thread_logger = (
        LoggerConfig()
        .set_level(LogLevel.DEBUG)
        .set_appender(ConsoleAppender(formatter))
        .set_appender(FileAppender("test_logs_threads.txt", formatter))
        .build()
    )
    threads = [
        threading.Thread(
            target=thread_logger.log,
            args=(LogLevel.INFO, f"message from thread {i}", {"thread": i}),
        )
        for i in range(10)
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    print("All threads finished, each log block above should be intact (not interleaved)")

    print("\nFinished testing Logger System")
