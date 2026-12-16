import json
import logging

import pytest

from baudshift.devtools import DeveloperRun, capture_logs, current_run, issue, log, span
from baudshift.devtools.cli import main
from baudshift.devtools.stats import percentile, summarize
from baudshift.cli import parse_args


def test_summary_stats():
    result = summarize([1, 2, 3, 4, 5])

    assert result["count"] == 5
    assert result["mean"] == 3
    assert result["median"] == 3
    assert result["p50"] == 3
    assert result["p95"] == 4.8
    assert result["min"] == 1
    assert result["max"] == 5
    assert percentile([], 0.5) == 0


def test_run_correlates_spans_events_issues_and_benchmarks(tmp_path):
    calls = []
    run = DeveloperRun("Renderer check", output_dir=tmp_path, tags={"area": "render"})

    with run:
        assert current_run() is run
        with run.span("render frame", frame=12):
            log("Started frame render", frame=12)
            result = run.benchmark(
                "render latency",
                lambda: calls.append("render"),
                warmup=2,
                iterations=4,
                tags={"renderer": "ascii"},
            )
            issue("Frame was dropped", severity="warning", code="render.frame.dropped", frame=12)
        assert result["summary"]["count"] == 4

    assert current_run() is None
    assert len(calls) == 6
    assert run.status == "completed"
    assert run.directory is not None

    data = json.loads((run.directory / "run.json").read_text(encoding="utf-8"))
    assert data["run"]["trace_id"] == run.trace_id
    assert data["benchmarks"][0]["trace_id"] == run.trace_id
    assert data["benchmarks"][0]["span_id"]
    assert data["issues"][0]["trace_id"] == run.trace_id
    assert data["run"]["id"] == data["issues"][0]["run_id"]
    assert data["benchmarks"][0]["related_issue_ids"] == [data["issues"][0]["id"]]
    assert data["issues"][0]["span_id"]
    assert any(span["parent_id"] for span in data["spans"])
    assert all(event["trace_id"] == run.trace_id for event in data["events"])

    assert (run.directory / "trace.jsonl").is_file()
    markdown = (run.directory / "report.md").read_text(encoding="utf-8")
    report = (run.directory / "report.html").read_text(encoding="utf-8")
    assert "Renderer check" in markdown
    assert "render latency" in markdown
    assert "Frame was dropped" in markdown
    assert data["issues"][0]["id"] in markdown
    assert "canvas" in report
    assert 'data-view="issues"' in report
    assert 'id="search"' in report
    assert run.trace_id in report


def test_failed_span_is_attached_to_an_issue_and_saved(tmp_path):
    run = DeveloperRun("Decoder failure", output_dir=tmp_path)

    with pytest.raises(ValueError, match="bad frame"):
        with run:
            with run.span("decode frame", pts=42):
                raise ValueError("bad frame")

    assert run.status == "failed"
    assert run.directory is not None
    data = json.loads((run.directory / "run.json").read_text(encoding="utf-8"))
    assert data["spans"][0]["status"] == "failed"
    assert len(data["issues"]) == 1
    assert data["issues"][0]["message"] == "decode frame: bad frame"
    assert data["issues"][0]["span_id"] == data["spans"][0]["id"]


def test_helpers_attach_to_the_current_run(tmp_path):
    run = DeveloperRun("Helper API", output_dir=tmp_path)

    with run:
        with span("playback"):
            log("Video opened")
            issue("No audio stream", severity="info", code="media.audio.missing")

    assert len(run.events) >= 5
    assert run.issues[0]["span_id"]


def test_developer_cli_lists_inspects_and_regenerates_reports(tmp_path, capsys):
    run = DeveloperRun("CLI run", output_dir=tmp_path)
    with run:
        run.record_benchmark("decode", [10, 12, 11], unit="fps")

    assert main(["list", "--runs-dir", str(tmp_path)]) == 0
    assert "CLI run" in capsys.readouterr().out

    assert main(["inspect", str(run.directory)]) == 0
    assert "Trace ID:" in capsys.readouterr().out

    output_dir = tmp_path / "regenerated"
    assert main(["report", str(run.directory / "run.json"), "--output-dir", str(output_dir)]) == 0
    assert (output_dir / "report.md").is_file()
    assert (output_dir / "report.html").is_file()


def test_python_logging_is_captured_with_trace_context(tmp_path):
    logger = logging.getLogger("baudshift.test.capture")
    run = DeveloperRun("Logging capture", output_dir=tmp_path)

    with run:
        with capture_logs(logger, level=logging.DEBUG):
            logger.warning("Audio device changed", extra={"device_name": "default"})

    rows = [event for event in run.events if event["event"] == "python.logging"]
    assert len(rows) == 1
    assert rows[0]["message"] == "Audio device changed"
    assert rows[0]["level"] == "warning"
    assert rows[0]["trace_id"] == run.trace_id
    assert rows[0]["details"]["logger"] == "baudshift.test.capture"
    assert rows[0]["details"]["fields"]["device_name"] == "default"


def test_playback_cli_parses_diagnostics_options(tmp_path):
    args = parse_args([
        "sample.mp4",
        "--no-audio",
        "--diagnostics",
        "--diagnostics-dir",
        str(tmp_path),
    ])

    assert args.diagnostics is True
    assert args.diagnostics_dir == tmp_path
    assert args.no_audio is True


def test_playback_cli_wraps_run_when_diagnostics_are_enabled(tmp_path, monkeypatch):
    from baudshift import cli

    def fake_play(args, developer_run=None):
        assert developer_run is not None
        developer_run.log("Playback test", event="playback.test")
        return 7

    monkeypatch.setattr(cli, "_play", fake_play)
    result = cli.main([
        "sample.mp4",
        "--diagnostics",
        "--diagnostics-dir",
        str(tmp_path),
    ])

    assert result == 7
    run_file = next(tmp_path.glob("*/run.json"))
    data = json.loads(run_file.read_text(encoding="utf-8"))
    assert data["run"]["status"] == "completed"
    assert any(event["event"] == "playback.test" for event in data["events"])
