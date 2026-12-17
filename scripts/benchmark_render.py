#!/usr/bin/env python3
"""Benchmark ASCII rendering and differential terminal output."""

from __future__ import annotations

import argparse
import json
import math
import platform
import statistics
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import av
import numpy as np
from blessed import Terminal
from av.video.reformatter import VideoReformatter

from baudshift.devtools import DeveloperRun
from baudshift.terminal.diff import DifferentialRenderer
from baudshift.video.renderer import create_ascii_lookup, render_ascii_frame


class FixedSizeTerminal:
    """Use Blessed ANSI capabilities with deterministic benchmark dimensions."""

    def __init__(self, width: int, height: int) -> None:
        self._terminal = Terminal(kind="xterm-256color", force_styling=True)
        self.width = width
        self.height = height

    def __getattr__(self, name: str) -> Any:
        return getattr(self._terminal, name)


def percentile(values: list[float], fraction: float) -> float:
    ordered = sorted(values)
    if not ordered:
        return 0.0
    position = (len(ordered) - 1) * fraction
    lower = math.floor(position)
    upper = math.ceil(position)
    if lower == upper:
        return ordered[lower]
    weight = position - lower
    return ordered[lower] * (1 - weight) + ordered[upper] * weight


def timing_summary(values: list[float]) -> dict[str, float]:
    return {
        "p50": round(statistics.median(values), 4) if values else 0.0,
        "p95": round(percentile(values, 0.95), 4),
        "mean": round(statistics.fmean(values), 4) if values else 0.0,
    }


def make_base_frame(width: int, height: int) -> np.ndarray:
    y, x = np.indices((height, width), dtype=np.uint16)
    frame = np.empty((height, width, 3), dtype=np.uint8)
    frame[..., 0] = (x * 255 // max(1, width - 1)).astype(np.uint8)
    frame[..., 1] = (y * 255 // max(1, height - 1)).astype(np.uint8)
    frame[..., 2] = ((x + y) * 127 // max(1, width + height - 2)).astype(np.uint8)
    return frame


def make_frame(
    scenario: str,
    frame_index: int,
    base: np.ndarray,
    rng: np.random.Generator,
) -> np.ndarray:
    if scenario == "static":
        return base
    if scenario == "sparse":
        frame = base.copy()
        height, width = frame.shape[:2]
        patch_width = max(2, width // 24)
        patch_height = max(2, height // 16)
        x = (frame_index * 7) % max(1, width - patch_width + 1)
        y = (frame_index * 5) % max(1, height - patch_height + 1)
        frame[y : y + patch_height, x : x + patch_width] = (
            255,
            (frame_index * 17) % 256,
            32,
        )
        return frame
    if scenario == "motion":
        return np.roll(base, shift=frame_index * 2, axis=1)
    if scenario == "noise":
        return rng.integers(0, 256, size=base.shape, dtype=np.uint8)
    raise ValueError(f"Unknown scenario: {scenario}")


def render_frame(
    frame: av.VideoFrame,
    args: argparse.Namespace,
    terminal: FixedSizeTerminal,
    reformatter: VideoReformatter,
    lookup: np.ndarray,
) -> str:
    return render_ascii_frame(
        frame,
        reformatter,
        args.width,
        args.height,
        lookup,
        terminal,
        title=None,
        color=args.color,
        color_depth=args.color_depth,
    )


def benchmark_scenario(args: argparse.Namespace, scenario: str) -> dict[str, Any]:
    terminal = FixedSizeTerminal(args.width, args.height)
    base = make_base_frame(args.width, args.height * 2)
    lookup = create_ascii_lookup(args.ramp)
    reformatter = VideoReformatter()
    diff_renderer = DifferentialRenderer(merge_gap=args.merge_gap)
    rng = np.random.default_rng(args.seed)
    render_ms: list[float] = []
    diff_ms: list[float] = []
    full_bytes = 0
    diff_bytes = 0

    for frame_index in range(-args.warmup, args.frames):
        pixels = make_frame(scenario, frame_index, base, rng)
        frame = av.VideoFrame.from_ndarray(pixels, format="rgb24")
        started = time.perf_counter_ns()
        rendered = render_frame(frame, args, terminal, reformatter, lookup)
        render_done = time.perf_counter_ns()
        diff_output = diff_renderer.render(rendered, terminal)
        diff_done = time.perf_counter_ns()
        if frame_index < 0:
            continue
        render_ms.append((render_done - started) / 1_000_000)
        diff_ms.append((diff_done - render_done) / 1_000_000)
        full_bytes += len(rendered.encode("utf-8"))
        diff_bytes += len(diff_output.encode("utf-8"))

    total_ms = sum(render_ms) + sum(diff_ms)
    return {
        "scenario": scenario,
        "dimensions": {"width": args.width, "height": args.height},
        "frames": len(render_ms),
        "color": args.color,
        "color_depth": args.color_depth,
        "render_ms": timing_summary(render_ms),
        "diff_ms": timing_summary(diff_ms),
        "combined_fps": round(1000 * len(render_ms) / total_ms, 3)
        if total_ms
        else 0.0,
        "output_bytes": {
            "full_frame_total": full_bytes,
            "differential_total": diff_bytes,
            "reduction_percent": round(100 * (1 - diff_bytes / full_bytes), 3) if full_bytes else 0.0,
        },
        "samples_ms": {"render": render_ms, "diff": diff_ms},
    }


def benchmark_clip(args: argparse.Namespace, path: Path) -> dict[str, Any]:
    terminal = FixedSizeTerminal(args.width, args.height)
    lookup = create_ascii_lookup(args.ramp)
    reformatter = VideoReformatter()
    diff_renderer = DifferentialRenderer(merge_gap=args.merge_gap)
    decode_ms: list[float] = []
    render_ms: list[float] = []
    diff_ms: list[float] = []
    full_bytes = 0
    diff_bytes = 0
    processed = 0

    with av.open(str(path)) as container:
        if not container.streams.video:
            raise ValueError(f"No video stream found: {path}")
        stream = container.streams.video[0]
        metadata = {
            "path": str(path.resolve()),
            "size_bytes": path.stat().st_size,
            "codec": stream.codec_context.name,
            "source_width": stream.codec_context.width,
            "source_height": stream.codec_context.height,
            "source_frame_rate": str(stream.average_rate)
            if stream.average_rate
            else None,
            "has_audio": bool(container.streams.audio),
        }
        frames = iter(container.decode(video=0))
        total_to_process = args.frames + args.warmup
        while processed < total_to_process:
            stage_start = time.perf_counter_ns()
            try:
                frame = next(frames)
            except StopIteration:
                break
            decode_done = time.perf_counter_ns()
            rendered = render_frame(frame, args, terminal, reformatter, lookup)
            render_done = time.perf_counter_ns()
            diff_output = diff_renderer.render(rendered, terminal)
            diff_done = time.perf_counter_ns()

            if processed >= args.warmup:
                decode_ms.append((decode_done - stage_start) / 1_000_000)
                render_ms.append((render_done - decode_done) / 1_000_000)
                diff_ms.append((diff_done - render_done) / 1_000_000)
                full_bytes += len(rendered.encode("utf-8"))
                diff_bytes += len(diff_output.encode("utf-8"))
            processed += 1

    measured = len(render_ms)
    total_ms = sum(decode_ms) + sum(render_ms) + sum(diff_ms)
    return {
        "input": metadata,
        "terminal_dimensions": {"width": args.width, "height": args.height},
        "color": args.color,
        "color_depth": args.color_depth,
        "warmup_frames": min(args.warmup, processed),
        "frames_processed": processed,
        "frames_measured": measured,
        "decode_ms": timing_summary(decode_ms),
        "render_ms": timing_summary(render_ms),
        "diff_ms": timing_summary(diff_ms),
        "pipeline_fps": round(1000 * measured / total_ms, 3) if total_ms else 0.0,
        "output_bytes": {
            "full_frame_total": full_bytes,
            "differential_total": diff_bytes,
            "reduction_percent": round(100 * (1 - diff_bytes / full_bytes), 3) if full_bytes else 0.0,
        },
        "samples_ms": {"decode": decode_ms, "render": render_ms, "diff": diff_ms},
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", action="append", type=Path, default=[])
    parser.add_argument("--width", type=int, default=120)
    parser.add_argument("--height", type=int, default=40)
    parser.add_argument("--frames", type=int, default=120)
    parser.add_argument("--warmup", type=int, default=10)
    parser.add_argument("--color", action="store_true")
    parser.add_argument("--color-depth", choices=("256", "truecolor"), default="256")
    parser.add_argument(
        "--scenarios",
        default="static,sparse,motion,noise",
        help="Synthetic scenarios: static,sparse,motion,noise (used without --input)",
    )
    parser.add_argument("--ramp", default=" .:-=+*#%@")
    parser.add_argument("--merge-gap", type=int, default=2)
    parser.add_argument("--seed", type=int, default=20261216)
    parser.add_argument("--json-out", type=Path)
    parser.add_argument("--report-dir", type=Path, default=Path(".baudshift/runs"))
    args = parser.parse_args()

    if args.width < 1 or args.height < 1:
        parser.error("--width and --height must be positive")
    if args.frames < 1 or args.warmup < 0:
        parser.error("--frames must be positive and --warmup non-negative")
    if not args.ramp:
        parser.error("--ramp cannot be empty")
    if args.merge_gap < 0:
        parser.error("--merge-gap cannot be negative")
    missing = [str(path) for path in args.input if not path.is_file()]
    if missing:
        parser.error("Input file(s) not found: " + ", ".join(missing))
    allowed = {"static", "sparse", "motion", "noise"}
    args.scenarios = [item.strip() for item in args.scenarios.split(",") if item.strip()]
    unknown = sorted(set(args.scenarios) - allowed)
    if not args.scenarios or unknown:
        parser.error(f"invalid scenarios: {unknown or args.scenarios}")
    return args


def main() -> int:
    args = parse_args()
    report = {
        "benchmark": "baudshift-render",
        "python": platform.python_version(),
        "platform": platform.platform(),
        "numpy": np.__version__,
        "pyav": av.__version__,
        "terminal": {
            "kind": "xterm-256color",
            "width": args.width,
            "height": args.height,
            "color_depth": args.color_depth,
        },
        "warmup_frames": args.warmup,
    }

    with DeveloperRun("ASCII render benchmark", output_dir=args.report_dir) as run:
        results = []
        if args.input:
            for path in args.input:
                with run.span("render media", input=str(path)):
                    result = benchmark_clip(args, path)
                    results.append(result)
                    label = path.name
                    samples = result["samples_ms"]
                    run.record_benchmark(
                        f"{label} pipeline",
                        [result["pipeline_fps"]],
                        unit="fps",
                        tags={"asset": str(path), "stage": "pipeline"},
                    )
                    for stage in ("decode", "render", "diff"):
                        run.record_benchmark(
                            f"{label} {stage}",
                            samples[stage],
                            unit="ms",
                            tags={"asset": str(path), "stage": stage},
                        )
                    run.record_benchmark(
                        f"{label} terminal output reduction",
                        [result["output_bytes"]["reduction_percent"]],
                        unit="%",
                        tags={"asset": str(path), "stage": "terminal.output"},
                    )
        else:
            for scenario in args.scenarios:
                with run.span("render scenario", scenario=scenario):
                    result = benchmark_scenario(args, scenario)
                    results.append(result)
                    samples = result["samples_ms"]
                    run.record_benchmark(
                        f"{scenario} render",
                        samples["render"],
                        unit="ms",
                        tags={"scenario": scenario, "stage": "render"},
                    )
                    run.record_benchmark(
                        f"{scenario} terminal diff",
                        samples["diff"],
                        unit="ms",
                        tags={"scenario": scenario, "stage": "diff"},
                    )
                    run.record_benchmark(
                        f"{scenario} combined pipeline",
                        [result["combined_fps"]],
                        unit="fps",
                        tags={"scenario": scenario, "stage": "pipeline"},
                    )
                    run.record_benchmark(
                        f"{scenario} terminal output reduction",
                        [result["output_bytes"]["reduction_percent"]],
                        unit="%",
                        tags={"scenario": scenario, "stage": "terminal.output"},
                    )

        report["results"] = results
        run.set_metadata("benchmark", report["benchmark"])
        run.set_metadata("input_count", len(results))
        run.set_metadata("warmup_frames", args.warmup)
        run.set_metadata("terminal", report["terminal"])
        rendered = json.dumps(report, indent=2)
        if args.json_out:
            args.json_out.parent.mkdir(parents=True, exist_ok=True)
            args.json_out.write_text(rendered + "\n", encoding="utf-8")
            print(f"Wrote {args.json_out}")
        else:
            print(rendered)

    print(f"Developer reports: {run.directory}")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
