from __future__ import annotations

import json
from pathlib import Path

from typing import Any


from .reports import write_reports


def save_run(
    data: dict[str, Any],
    directory: Path,
    events: list[dict[str, Any]],
    spans: list[dict[str, Any]],
    issues: list[dict[str, Any]],
    benchmarks: list[dict[str, Any]],
) -> Path:

    directory.mkdir(parents=True, exist_ok=True)
    write_json(directory / "run.json", data)

    rows = []
    rows.extend({"kind": "event", **row} for row in events)
    rows.extend({"kind": "span", **row} for row in spans)
    rows.extend({"kind": "issue", **row} for row in issues)
    rows.extend({"kind": "benchmark", **row} for row in benchmarks)
    rows.sort(key=lambda row: row.get("timestamp") or row.get("started_at") or "")
    (directory / "trace.jsonl").write_text(
        "".join(json.dumps(row, ensure_ascii=False, default=str) + "\n" for row in rows),
        encoding="utf-8",
    )

    write_reports(data, directory)

    return directory

def write_json(path: Path, data: dict[str, Any]) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")

    temporary.write_text(
        json.dumps(data, indent=2, ensure_ascii=False, default=str) + "\n",
        encoding="utf-8",
    )

    temporary.replace(path)
