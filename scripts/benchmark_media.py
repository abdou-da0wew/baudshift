#!/usr/bin/env python3
"""Benchmark PyAV video/audio decoding on supplied files or a generated fixture."""

from __future__ import annotations

import argparse
import json
import math
import platform
import statistics
import tempfile
import time
from fractions import Fraction
from pathlib import Path
from typing import Any
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import av
from baudshift.devtools import DeveloperRun
import numpy as np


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


def generate_clip(path: Path, width: int, height: int, frames: int, fps: int) -> float:
    started = time.perf_counter()
    with av.open(str(path), mode="w", format="matroska") as output:
        stream = output.add_stream("ffv1", rate=fps)
        stream.codec_context.width = width
        stream.codec_context.height = height
        stream.codec_context.pix_fmt = "yuv420p"
        y, x = np.indices((height, width), dtype=np.uint16)
        for frame_index in range(frames):
            pixels = np.empty((height, width, 3), dtype=np.uint8)
            pixels[..., 0] = (x * 3 + frame_index * 13) % 256
            pixels[..., 1] = (y * 5 + frame_index * 7) % 256
            pixels[..., 2] = ((x + y) * 2 + frame_index * 19) % 256
            frame = av.VideoFrame.from_ndarray(pixels, format="rgb24")
            frame.pts = frame_index
            frame.time_base = Fraction(1, fps)
            for packet in stream.encode(frame):
                output.mux(packet)
        for packet in stream.encode():
            output.mux(packet)
    return (time.perf_counter() - started) * 1000


def stream_metadata(path: Path) -> dict[str, Any]:
    with av.open(str(path)) as container:
        video_streams = container.streams.video
        audio_streams = container.streams.audio
        if not video_streams:
            raise ValueError(f"No video stream found: {path}")

        video = video_streams[0]
        audio = audio_streams[0] if audio_streams else None
        return {
            "path": str(path.resolve()),
            "size_bytes": path.stat().st_size,
            "duration_seconds": float(container.duration / av.time_base)
            if container.duration is not None
            else None,
            "video": {
                "codec": video.codec_context.name,
                "width": video.codec_context.width,
                "height": video.codec_context.height,
                "frame_rate": str(video.average_rate) if video.average_rate else None,
            },
            "audio": None
            if audio is None
            else {
                "codec": audio.codec_context.name,
                "sample_rate": audio.codec_context.sample_rate,
                "channels": len(audio.codec_context.layout.channels)
                if audio.codec_context.layout
                else None,
            },
        }


def decode_video_once(path: Path) -> dict[str, Any]:
    conversion_ms: list[float] = []
    decoded_frames = 0
    decoded_bytes = 0
    started = time.perf_counter()
    with av.open(str(path)) as container:
        for frame in container.decode(video=0):
            frame_started = time.perf_counter()
            rgb = frame.to_ndarray(format="rgb24")
            conversion_ms.append((time.perf_counter() - frame_started) * 1000)
            decoded_bytes += int(rgb.nbytes)
            decoded_frames += 1
    elapsed = time.perf_counter() - started
    return {
        "frames": decoded_frames,
        "decoded_rgb_bytes": decoded_bytes,
        "elapsed_ms": elapsed * 1000,
        "fps": decoded_frames / elapsed if elapsed else 0.0,
        "throughput_mib_s": decoded_bytes / (1024 * 1024) / elapsed if elapsed else 0.0,
        "frame_conversion_ms": {
            "p50": statistics.median(conversion_ms) if conversion_ms else 0.0,
            "p95": percentile(conversion_ms, 0.95),
            "mean": statistics.fmean(conversion_ms) if conversion_ms else 0.0,
        },
    }


def decode_audio_once(path: Path) -> dict[str, Any] | None:
    frame_ms: list[float] = []
    decoded_frames = 0
    decoded_samples = 0
    decoded_bytes = 0
    started = time.perf_counter()
    with av.open(str(path)) as container:
        if not container.streams.audio:
            return None
        for frame in container.decode(audio=0):
            frame_started = time.perf_counter()
            samples = frame.to_ndarray()
            frame_ms.append((time.perf_counter() - frame_started) * 1000)
            decoded_frames += 1
            decoded_samples += int(frame.samples)
            decoded_bytes += int(samples.nbytes)
    elapsed = time.perf_counter() - started
    return {
        "frames": decoded_frames,
        "samples": decoded_samples,
        "decoded_bytes": decoded_bytes,
        "elapsed_ms": elapsed * 1000,
        "frames_per_second": decoded_frames / elapsed if elapsed else 0.0,
        "conversion_ms": {
            "p50": statistics.median(frame_ms) if frame_ms else 0.0,
            "p95": percentile(frame_ms, 0.95),
            "mean": statistics.fmean(frame_ms) if frame_ms else 0.0,
        },
    }


def benchmark_file(path: Path, repeats: int) -> dict[str, Any]:
    metadata = stream_metadata(path)
    results = []
    for _ in range(repeats):
        video = decode_video_once(path)
        audio = decode_audio_once(path)
        results.append({"video": video, "audio": audio})

    fps_values = [result["video"]["fps"] for result in results]
    return {
        "input": metadata,
        "repeats": results,
        "summary": {
            "video_fps_p50": round(statistics.median(fps_values), 3),
            "video_fps_p95": round(percentile(fps_values, 0.95), 3),
            "video_decode_ms_p50": round(
                statistics.median(result["video"]["elapsed_ms"] for result in results),
                3,
            ),
            "audio_decoded": metadata["audio"] is not None,
        },
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "inputs",
        nargs="*",
        type=Path,
        help="Media files to decode. With no inputs, benchmark a generated FFV1 fixture.",
    )
    parser.add_argument("--width", type=int, default=640)
    parser.add_argument("--height", type=int, default=360)
    parser.add_argument("--frames", type=int, default=300)
    parser.add_argument("--fps", type=int, default=30)
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--keep", type=Path, help="Keep the generated fixture at this path")
    parser.add_argument("--json-out", type=Path)
    parser.add_argument("--report-dir", type=Path, default=Path(".baudshift/runs"))
    args = parser.parse_args()

    if args.width < 16 or args.height < 16:
        parser.error("--width and --height must be at least 16")
    if args.frames < 1 or args.fps < 1 or args.repeats < 1:
        parser.error("--frames, --fps and --repeats must be positive")
    missing = [str(path) for path in args.inputs if not path.is_file()]
    if missing:
        parser.error("Input file(s) not found: " + ", ".join(missing))
    return args


def main() -> int:
    args = parse_args()
    temporary_directory = None
    generated = False
    if args.inputs:
        paths = args.inputs
        encode_ms = None
    else:
        generated = True
        if args.keep:
            args.keep.parent.mkdir(parents=True, exist_ok=True)
            clip_path = args.keep
        else:
            temporary_directory = tempfile.TemporaryDirectory(prefix="baudshift-bench-")
            clip_path = Path(temporary_directory.name) / "synthetic.mkv"
        encode_ms = generate_clip(clip_path, args.width, args.height, args.frames, args.fps)
        paths = [clip_path]

    try:
        with DeveloperRun("Media decode benchmark", output_dir=args.report_dir) as run:
            run.log("Media benchmark started", benchmark="media-decode", inputs=len(paths))
            reports = []
            for path in paths:
                with run.span("media file decode", path=str(path)):
                    result = benchmark_file(path, args.repeats)
                    reports.append(result)
                    label = path.name
                    video_repeats = [item["video"] for item in result["repeats"]]
                    run.record_benchmark(
                        f"{label} video decode",
                        [item["fps"] for item in video_repeats],
                        unit="fps",
                        tags={"asset": str(path), "stage": "video.decode"},
                    )
                    run.record_benchmark(
                        f"{label} video conversion p95",
                        [item["frame_conversion_ms"]["p95"] for item in video_repeats],
                        unit="ms",
                        tags={"asset": str(path), "stage": "video.convert"},
                    )
                    audio_repeats = [item["audio"] for item in result["repeats"] if item["audio"]]
                    if audio_repeats:
                        run.record_benchmark(
                            f"{label} audio decode",
                            [item["frames_per_second"] for item in audio_repeats],
                            unit="frames/s",
                            tags={"asset": str(path), "stage": "audio.decode"},
                        )
                        run.record_benchmark(
                            f"{label} audio conversion p95",
                            [item["conversion_ms"]["p95"] for item in audio_repeats],
                            unit="ms",
                            tags={"asset": str(path), "stage": "audio.convert"},
                        )

            if generated:
                reports[0]["generated_fixture"] = {
                    "width": args.width,
                    "height": args.height,
                    "frames": args.frames,
                    "fps": args.fps,
                    "encode_ms": round(encode_ms or 0.0, 3),
                }
            report = {
                "benchmark": "baudshift-media-decode",
                "python": platform.python_version(),
                "pyav": av.__version__,
                "platform": platform.platform(),
                "repeats": args.repeats,
                "results": reports,
            }
            run.set_metadata("benchmark", report["benchmark"])
            run.set_metadata("input_count", len(reports))
            run.set_metadata("repeats", args.repeats)
            rendered = json.dumps(report, indent=2)
            if args.json_out:
                args.json_out.parent.mkdir(parents=True, exist_ok=True)
                args.json_out.write_text(rendered + "\n", encoding="utf-8")
            print(rendered)

        print(f"Developer reports: {run.directory}")
    finally:
        if temporary_directory is not None:
            temporary_directory.cleanup()
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
