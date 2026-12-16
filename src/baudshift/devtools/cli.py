from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from .reports import write_reports


def load_run(path: Path) -> tuple[dict[str, Any], Path]:
    source = path / "run.json" if path.is_dir() else path
    if not source.is_file():
        raise FileNotFoundError(f"No run.json found at {source}")
    return json.loads(source.read_text(encoding="utf-8")), source.parent


def list_runs(directory: Path) -> int:
    files = sorted(directory.glob("*/run.json"), key=lambda path: path.stat().st_mtime, reverse=True)
    if not files:
        print(f"No runs found in {directory}")
        return 0

    print(f"{'STATUS':<11} {'DURATION':>11}  {'ISSUES':>6}  RUN")
    for source in files:
        data = json.loads(source.read_text(encoding="utf-8"))
        run = data.get("run", {})
        print(
            f"{run.get('status', '?'):<11} "
            f"{run.get('duration_ms', 0):>8.1f} ms  "
            f"{len(data.get('issues', [])):>6}  "
            f"{run.get('name', source.parent.name)}"
        )
        print(f"{'':<33}{source.parent}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Inspect Baudshift runs and developer reports.")
    commands = parser.add_subparsers(dest="command", required=True)

    list_parser = commands.add_parser("list", help="List saved developer runs.")
    list_parser.add_argument("--runs-dir", type=Path, default=Path(".baudshift/runs"))

    report_parser = commands.add_parser("report", help="Regenerate Markdown and HTML reports.")
    report_parser.add_argument("run", type=Path, help="Run directory or path to run.json.")
    report_parser.add_argument("--output-dir", type=Path)

    inspect_parser = commands.add_parser("inspect", help="Print a run summary.")
    inspect_parser.add_argument("run", type=Path)

    args = parser.parse_args(argv)
    if args.command == "list":
        return list_runs(args.runs_dir)

    data, source_dir = load_run(args.run)
    if args.command == "report":
        markdown_path, html_path = write_reports(data, args.output_dir or source_dir)
        print(f"Markdown: {markdown_path}")
        print(f"HTML:     {html_path}")
        return 0

    run = data.get("run", {})
    print(f"{run.get('name', 'Baudshift run')} [{run.get('status', 'unknown')}]")
    print(f"Run ID:   {run.get('id', '-')}")
    print(f"Trace ID: {run.get('trace_id', '-')}")
    print(f"Duration: {run.get('duration_ms', 0):.2f} ms")
    print(f"Benchmarks: {len(data.get('benchmarks', []))}")
    print(f"Spans:      {len(data.get('spans', []))}")
    print(f"Issues:     {len(data.get('issues', []))}")
    print(f"Report:     {source_dir / 'report.html'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
