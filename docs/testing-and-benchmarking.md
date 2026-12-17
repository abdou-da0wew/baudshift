# Testing and benchmarking

## High-resolution color rendering

Playback uses the full available terminal dimensions by default. The color renderer defaults to an xterm 256-color palette and vectorized row-run detection to reduce Python work and ANSI output while retaining the requested character resolution. Use `--color-depth truecolor` with `--color` for exact 24-bit colors when fidelity matters more than rendering speed.

## Install the project and test tools

Use the project-local `.venv`; this installs the project's runtime dependencies and optional test tools without modifying system Python:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -e '.[test]'
```

Run the deterministic and local-media tests:

```sh
.venv/bin/python -m pytest
```

The normal suite does not require a physical audio output. `tests/test_real_assets.py` checks that the optional local clips in `assets/` decode their video and audio streams, and skips a clip when the file is absent.

The real PortAudio integration test is explicitly opt-in:

```sh
BAUDSHIFT_TEST_AUDIO=1 .venv/bin/python -m pytest -m audio_hardware -v
```

That test decodes non-silent AAC frames from `assets/oiia_cat.mp4`, resamples them with PyAV, writes a short attenuated sample through PortAudio's PulseAudio host API and PipeWire's default output sink, and verifies that the stream opens and closes cleanly. It does not replace or mock `sounddevice`. Running it requires the native PortAudio shared library and an active user audio session. On Ubuntu/Debian, the shared library is provided by `libportaudio2`. Leave `BAUDSHIFT_TEST_AUDIO` unset on machines without an audio output device.

## Benchmark media decoding

Benchmark both supplied clips, decoding video and audio separately without opening an audio output device:

```sh
.venv/bin/python scripts/benchmark_media.py \
  assets/badapple.mov assets/oiia_cat.mp4 \
  --repeats 3 \
  --json-out /tmp/baudshift-media-benchmark.json
```

The report includes source codec/resolution/frame-rate metadata, decoded frame/sample counts, video FPS, throughput, per-frame conversion timings, and repeat summaries. With no input paths, the script generates a deterministic FFV1 fixture and benchmarks that instead.

## Benchmark real ASCII rendering

Run the same clips through the existing ASCII renderer and differential terminal renderer:

```sh
.venv/bin/python scripts/benchmark_render.py \
  --input assets/badapple.mov \
  --input assets/oiia_cat.mp4 \
  --width 120 --height 40 \
  --frames 300 --warmup 10 --color \
  --json-out /tmp/baudshift-render-benchmark.json
```

This records decode, ASCII-render, and differential-output timings, estimated processing FPS, full-frame output bytes, differential output bytes, and the byte reduction. `--frames` limits work per input after warmup. Without `--input`, the script benchmarks deterministic static, sparse-change, motion, and noise scenarios.

Benchmark results depend on CPU load, terminal dimensions, color mode, and codec. Compare repeated runs on the same machine with the same options; do not treat a single run as a universal performance claim.

## Developer diagnostics and benchmark reports

Baudshift includes a development toolkit for tracing work, recording issues, and collecting repeatable measurements. It uses the standard library and does not require a monitoring service.

    from baudshift.devtools import DeveloperRun, issue, log, span

    with DeveloperRun("Video playback", tags={"input": "sample.mp4"}) as run:
        with run.span("video.decode", stream=0):
            log("Decoder opened", codec="h264")
            run.benchmark(
                "frame conversion",
                lambda: frame.to_ndarray(format="rgb24"),
                warmup=5,
                iterations=50,
            )

        try:
            with span("audio.output", device="default"):
                open_audio_output()
        except RuntimeError as error:
            issue(
                "Audio output could not start",
                code="audio.output.start",
                error=str(error),
            )

DeveloperRun creates one run ID and trace ID. Nested spans record their parent, start/end timestamps, duration, status, and attributes. Logs, issues, spans, and benchmark measurements share that trace ID; events inside a span also carry its span ID. Exceptions raised inside spans are recorded with their stack trace and then re-raised.

run.benchmark(name, action, warmup=2, iterations=10) runs warmups, times each measured call in milliseconds, and stores the sample distribution. Use run.record_benchmark(name, values, unit="fps", tags={...}) when the application already measured a value such as throughput, frame rate, memory, or output reduction.

The module-level helpers log(...), issue(...), and span(...) attach to the active DeveloperRun, so lower-level code can add context without passing a logger through every function. Outside a run, those helpers are safe no-ops.

Python logging can be connected without replacing the application's logger:

    import logging
    from baudshift.devtools import DeveloperRun, capture_logs

    logger = logging.getLogger("baudshift.audio")
    with DeveloperRun("Audio startup") as run:
        with capture_logs(logger):
            logger.info("Opening output device")

Captured records inherit the active run and span IDs, and keep their logger name and source location.

Every run is saved under .baudshift/runs by default:

    .baudshift/runs/<date>-<run-name>-<id>/
    ├── run.json
    ├── trace.jsonl
    ├── report.md
    └── report.html

run.json contains the environment, benchmark samples and summaries, spans, events, and issues. trace.jsonl is a line-oriented timeline for quick inspection and external tooling. report.md gives a compact development summary. report.html is a self-contained local dashboard with benchmark charts, tabs for traces and issues, search, level filtering, and row details.

Normal playback can be traced too. Enable diagnostics only when you want a run bundle:

    baudshift sample.mp4 --diagnostics
    baudshift sample.mp4 --no-audio --diagnostics --diagnostics-dir /tmp/baudshift-runs

The playback reports includes media-open and audio-output setup spans, per-frame render spans, pause/resume events, and terminal viewport issues. Without --diagnostics, playback does not create diagnostic files.

Inspect saved runs from the terminal:

    baudshift-dev list
    baudshift-dev inspect .baudshift/runs/<run-folder>
    baudshift-dev report .baudshift/runs/<run-folder>

Both existing benchmark scripts now create correlated Markdown and HTML reports automatically. Use --report-dir to choose another run directory; the existing --json-out option continues to write the original benchmark payload:

    .venv/bin/python scripts/benchmark_media.py assets/oiia_cat.mp4 --repeats 3
    .venv/bin/python scripts/benchmark_render.py --input assets/oiia_cat.mp4 --frames 300

Each input file or synthetic scenario is represented by a trace span. The stage measurements are attached to that span, so a chart entry can be followed back to the work and issues that produced it.
