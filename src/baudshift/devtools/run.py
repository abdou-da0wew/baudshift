from __future__ import annotations

import contextvars
import platform
import socket
import sys
import threading
import time
import traceback
import uuid
from datetime import datetime
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Callable, Iterator

from .helpers import safe_value, slugify, timestamp
from .stats import summarize
from .storage import save_run


_active_run: contextvars.ContextVar[DeveloperRun | None] = contextvars.ContextVar(
    "baudshift_active_run", default=None
)
_active_span: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "baudshift_active_span", default=None
)


class DeveloperRun:
    def __init__(
        self,
        name: str,
        output_dir: str | Path = ".baudshift/runs",
        tags: dict[str, Any] | None = None,
    ) -> None:
        self.name = name
        self.output_dir = Path(output_dir)
        self.run_id = uuid.uuid4().hex
        self.trace_id = uuid.uuid4().hex
        self.started_at = timestamp()
        self.finished_at: str | None = None
        self.status = "running"
        self.tags = safe_value(tags or {})
        self.metadata: dict[str, Any] = {}
        self.events: list[dict[str, Any]] = []
        self.spans: list[dict[str, Any]] = []
        self.issues: list[dict[str, Any]] = []
        self.benchmarks: list[dict[str, Any]] = []
        self._lock = threading.RLock()
        self._reported_exceptions: set[int] = set()
        self._run_token: contextvars.Token | None = None
        self._span_token: contextvars.Token | None = None
        self.directory: Path | None = None

    def __enter__(self) -> DeveloperRun:
        self._run_token = _active_run.set(self)
        self._span_token = _active_span.set(None)
        self.log("Run started", event="run.started", name=self.name)
        return self

    def __exit__(self, exc_type, exc_value, exc_traceback) -> bool:
        if exc_value is not None:
            self.status = "failed"
            if id(exc_value) not in self._reported_exceptions:
                self.issue(
                    str(exc_value),
                    severity="error",
                    code=type(exc_value).__name__,
                    stack="".join(traceback.format_exception(exc_type, exc_value, exc_traceback)),
                )
        else:
            self.status = "completed"

        self.finished_at = timestamp()
        self.log("Run finished", event="run.finished", status=self.status)
        self.save()
        if self._span_token is not None:
            _active_span.reset(self._span_token)
        if self._run_token is not None:
            _active_run.reset(self._run_token)
        return False

    @property
    def duration_ms(self) -> float:
        end = self.finished_at or timestamp()
        started = datetime.fromisoformat(self.started_at)
        finished = datetime.fromisoformat(end)
        return max(0.0, (finished - started).total_seconds() * 1000)

    def log(self, message: str, level: str = "info", event: str = "log", **details: Any):
        row = {
            "id": uuid.uuid4().hex[:12],
            "timestamp": timestamp(),
            "run_id": self.run_id,
            "level": level.lower(),
            "event": event,
            "message": message,
            "trace_id": self.trace_id,
            "span_id": _active_span.get(),
            "details": safe_value(details),
        }
        with self._lock:
            self.events.append(row)
        return row

    def issue(
        self,
        message: str,
        severity: str = "error",
        code: str | None = None,
        **details: Any,
    ):
        row = {
            "id": uuid.uuid4().hex[:12],
            "timestamp": timestamp(),
            "run_id": self.run_id,
            "severity": severity.lower(),
            "code": code or "manual.issue",
            "message": message,
            "trace_id": self.trace_id,
            "span_id": _active_span.get(),
            "details": safe_value(details),
        }
        with self._lock:
            self.issues.append(row)
        self.log(
            message,
            level=row["severity"],
            event="issue.recorded",
            issue_id=row["id"],
            code=row["code"],
        )
        return row

    @contextmanager
    def span(self, name: str, **attributes: Any) -> Iterator[dict[str, Any]]:
        span_id = uuid.uuid4().hex[:16]
        parent_id = _active_span.get()
        row = {
            "id": span_id,
            "parent_id": parent_id,
            "run_id": self.run_id,
            "name": name,
            "trace_id": self.trace_id,
            "started_at": timestamp(),
            "finished_at": None,
            "duration_ms": None,
            "status": "running",
            "attributes": safe_value(attributes),
        }
        with self._lock:
            self.spans.append(row)

        token = _active_span.set(span_id)
        self.log(f"{name} started", event="span.started", span_name=name)
        started = time.perf_counter_ns()
        try:
            yield row
        except BaseException as exc:
            row["status"] = "failed"
            if id(exc) not in self._reported_exceptions:
                self._reported_exceptions.add(id(exc))
                self.issue(
                    f"{name}: {exc}",
                    severity="error",
                    code=type(exc).__name__,
                    stack=traceback.format_exc(),
                )
            raise
        finally:
            row["duration_ms"] = (time.perf_counter_ns() - started) / 1_000_000
            row["finished_at"] = timestamp()
            if row["status"] == "running":
                row["status"] = "completed"
            self.log(
                f"{name} finished",
                event="span.finished",
                span_name=name,
                status=row["status"],
                duration_ms=round(row["duration_ms"], 4),
            )
            _active_span.reset(token)

    def record_benchmark(
        self,
        name: str,
        values: list[float],
        unit: str = "ms",
        tags: dict[str, Any] | None = None,
    ):
        samples = [float(value) for value in values]
        row = {
            "id": uuid.uuid4().hex[:12],
            "name": name,
            "run_id": self.run_id,
            "unit": unit,
            "samples": samples,
            "summary": summarize(samples),
            "tags": safe_value(tags or {}),
            "trace_id": self.trace_id,
            "span_id": _active_span.get(),
            "timestamp": timestamp(),
        }
        with self._lock:
            self.benchmarks.append(row)
        self.log(
            f"Recorded benchmark: {name}",
            event="benchmark.recorded",
            benchmark_id=row["id"],
            unit=unit,
            count=len(samples),
        )
        return row

    def benchmark(
        self,
        name: str,
        action: Callable[[], Any],
        warmup: int = 2,
        iterations: int = 10,
        tags: dict[str, Any] | None = None,
    ):
        if warmup < 0 or iterations < 1:
            raise ValueError("warmup must be non-negative and iterations must be positive")

        values = []
        with self.span(f"benchmark: {name}", warmup=warmup, iterations=iterations):
            for _ in range(warmup):
                action()
            for index in range(iterations):
                with self.span(f"{name} · sample {index + 1}", sample=index + 1):
                    started = time.perf_counter_ns()
                    action()
                    elapsed = (time.perf_counter_ns() - started) / 1_000_000
                values.append(elapsed)
            return self.record_benchmark(name, values, unit="ms", tags=tags)

    def set_metadata(self, name: str, value: Any) -> None:
        self.metadata[name] = safe_value(value)

    def data(self) -> dict[str, Any]:
        benchmarks = []
        span_lookup = {item["id"]: item for item in self.spans}
        for benchmark in self.benchmarks:
            row = dict(benchmark)
            span_id = row.get("span_id")
            span = span_lookup.get(span_id)
            related_spans = {span_id, span.get("parent_id") if span else None}
            related_spans.discard(None)
            row["related_issue_ids"] = [
                item["id"]
                for item in self.issues
                if item.get("span_id") in related_spans
            ]
            benchmarks.append(row)

        return {
            "schema_version": 1,
            "run": {
                "id": self.run_id,
                "trace_id": self.trace_id,
                "name": self.name,
                "status": self.status,
                "started_at": self.started_at,
                "finished_at": self.finished_at,
                "duration_ms": round(self.duration_ms, 3),
                "tags": self.tags,
            },
            "environment": {
                "python": sys.version.split()[0],
                "platform": platform.platform(),
                "machine": platform.machine(),
                "host": socket.gethostname(),
            },
            "metadata": self.metadata,
            "benchmarks": benchmarks,
            "spans": self.spans,
            "events": self.events,
            "issues": self.issues,
        }

    def save(self) -> Path:
        started = datetime.fromisoformat(self.started_at).strftime("%Y%m%d-%H%M%S")
        slug = slugify(self.name)
        self.directory = self.output_dir / f"{started}-{slug}-{self.run_id[:8]}"
        return save_run(
            self.data(),
            self.directory,
            self.events,
            self.spans,
            self.issues,
            self.benchmarks,
        )


def current_run() -> DeveloperRun | None:
    return _active_run.get()
