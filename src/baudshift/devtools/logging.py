from __future__ import annotations

import logging
import traceback

from .run import current_run


class RunLogHandler(logging.Handler):
    def emit(self, record: logging.LogRecord) -> None:
        run = current_run()
        if run is None:
            return

        details = {
            "logger": record.name,
            "source": f"{record.pathname}:{record.lineno}",
            "function": record.funcName,
        }
        reserved = set(logging.makeLogRecord({}).__dict__)
        fields = {key: value for key, value in record.__dict__.items() if key not in reserved}
        if fields:
            details["fields"] = fields
        if record.exc_info:
            details["exception"] = "".join(traceback.format_exception(*record.exc_info))
        run.log(
            record.getMessage(),
            level=record.levelname.lower(),
            event="python.logging",
            **details,
        )


class LogCapture:
    def __init__(self, logger: logging.Logger, level: int) -> None:
        self.logger = logger
        self.handler = RunLogHandler(level)

    def __enter__(self) -> RunLogHandler:
        self.logger.addHandler(self.handler)
        return self.handler

    def __exit__(self, exc_type, exc_value, exc_traceback) -> bool:
        self.logger.removeHandler(self.handler)
        self.handler.close()
        return False


def capture_logs(
    logger: logging.Logger | None = None,
    level: int = logging.INFO,
) -> LogCapture:
    return LogCapture(logger or logging.getLogger("baudshift"), level)
