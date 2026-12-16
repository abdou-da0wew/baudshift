from __future__ import annotations

from contextlib import nullcontext

from .logging import capture_logs
from .run import DeveloperRun, current_run


def log(message: str, level: str = "info", **details):
    run = current_run()
    if run is not None:
        return run.log(message, level=level, **details)
    return None


def issue(message: str, severity: str = "error", code: str | None = None, **details):
    run = current_run()
    if run is not None:
        return run.issue(message, severity=severity, code=code, **details)
    return None


def span(name: str, **attributes):
    run = current_run()
    return run.span(name, **attributes) if run is not None else nullcontext()


__all__ = ["DeveloperRun", "capture_logs", "current_run", "issue", "log", "span"]
