import argparse
from contextlib import nullcontext
import queue
import threading
import time
from pathlib import Path

import av
from av.video.reformatter import VideoReformatter
from blessed import Terminal

from baudshift.audio.output import setup_audio_stream, start_audio_player
from baudshift.devtools import DeveloperRun
from baudshift.media.decoder import start_demux_worker
from baudshift.terminal.diff import DifferentialRenderer
from baudshift.terminal.viewport import check_viewport_guard, render_too_small_warning
from baudshift.video.renderer import (
    calculate_render_dimensions,
    create_ascii_lookup,
    render_ascii_frame,
)


class BaudShiftError(Exception):
    def __init__(self, message, code):
        super().__init__(message)
        self.message = message
        self.code = code

    def __str__(self):
        return super().__str__()


def parse_args(argv=None):
    arg_parser = argparse.ArgumentParser(
        description="Play a video in the terminal in the form of ASCII."
    )
    arg_parser.add_argument("video_path", type=Path, help="Path to the video file.")

    arg_parser.add_argument(
        "-n", "--no-audio", action="store_true", help="Disable audio playback."
    )
    arg_parser.add_argument(
        "-c",
        "--color",
        action="store_true",
        help="Display colored ASCII. Most suited with -r '█'.",
    )
    arg_parser.add_argument(
        "-w",
        "--width",
        type=int,
        default=None,
        help="Width of the ASCII output. Pass 0 to use the entire width of the terminal.",
    )
    arg_parser.add_argument(
        "-i",
        "--height",
        type=int,
        default=None,
        help="Height of the ASCII output. Pass 0 to use the entire height of the terminal.",
    )
    arg_parser.add_argument(
        "--color-depth",
        choices=("256", "truecolor"),
        default="256",
        help="Color palette depth for --color (default: 256 for faster rendering).",
    )
    arg_parser.add_argument(
        "-r",
        "--ramp",
        type=str,
        default=" .:-=+*#%@",
        help="Ramp of characters for ASCII output. Default ' .:-=+*#%%@'.",
    )
    arg_parser.add_argument(
        "-t",
        "--title",
        type=str,
        nargs="?",
        const="AUTO",
        default=None,
        help="Displays the title of the video on the top row of the terminal.",
    )

    arg_parser.add_argument("--diagnostics", action="store_true", help="Write a correlated playback report.")
    arg_parser.add_argument("--diagnostics-dir", type=Path, default=Path(".baudshift/runs"))
    args = arg_parser.parse_args(argv)
    return args



def _play(args, developer_run=None):
    video_path = Path(args.video_path)

    with developer_run.span("media.open", path=str(video_path)) if developer_run else nullcontext():
        container = av.open(video_path)
        v_stream = container.streams.video[0]

    if developer_run:
        developer_run.log("Playback opened", event="playback.started", path=str(video_path))

    fps = float(v_stream.average_rate)
    reformatter = VideoReformatter()
    lookup = create_ascii_lookup(args.ramp)
    term = Terminal()
    differential_renderer = DifferentialRenderer()

    video_queue = queue.Queue(100)
    audio_queue = queue.Queue(100)

    demux_pause_event = threading.Event()
    demux_pause_event.set()

    stop_event = threading.Event()

    demux_thread = start_demux_worker(
        container,
        video_queue,
        audio_queue,
        demux_pause_event,
        args.no_audio,
        stop_event,
    )
    audio_thread = None

    pause_event = threading.Event()
    pause_event.set()

    state = {"audio_start_time": None, "stream": None}

    if not args.no_audio:
        with developer_run.span("audio.output.setup") if developer_run else nullcontext():
            device_sample_rate = setup_audio_stream()
            audio_thread, state = start_audio_player(
                audio_queue, device_sample_rate, pause_event, state, stop_event
            )

        while state["audio_start_time"] is None:
            time.sleep(0.05)
        audio_start_time = state["audio_start_time"]

    else:
        state["audio_start_time"] = time.time()
        audio_start_time = state["audio_start_time"]

    should_break = False
    time_paused = 0

    try:
        with term.fullscreen(), term.hidden_cursor(), term.cbreak():
            while True:
                if should_break:
                    break

                packet = video_queue.get()
                if packet is None:
                    break
                for v_frame in packet.decode():
                    while audio_start_time is None:
                        time.sleep(0.01)
                    target_sec = float(v_frame.pts * v_stream.time_base)
                    elapsed_audio = time.time() - audio_start_time - time_paused

                    if target_sec < elapsed_audio - (1 / fps):
                        continue
                    while True:
                        elapsed_audio = time.time() - audio_start_time - time_paused
                        diff = target_sec - elapsed_audio
                        if diff <= 0:
                            break
                        time.sleep(min(diff, 0.02))

                    render_width, render_height = calculate_render_dimensions(
                        term,
                        v_stream,
                        args.width,
                        args.height,
                        args.title,
                    )

                    is_valid, msg = check_viewport_guard(term)
                    if not is_valid:
                        if developer_run:
                            developer_run.issue(msg, severity="warning", code="terminal.viewport.small")
                        render_too_small_warning(term, msg)
                        break
                    if args.title == "AUTO":
                        args.title = str(video_path)
                    render_attributes = {
                        "pts": v_frame.pts,
                        "render_width": render_width,
                        "render_height": render_height,
                        "render_cells": render_width * render_height,
                        "terminal_width": int(term.width),
                        "terminal_height": int(term.height),
                        "color": args.color,
                        "color_depth": args.color_depth,
                    }
                    with developer_run.span("video.render", **render_attributes) if developer_run else nullcontext() as render_span:
                        ascii_grid = render_ascii_frame(
                            v_frame,
                            reformatter,
                            render_width,
                            render_height,
                            lookup,
                            term,
                            args.title,
                            args.color,
                            args.color_depth,
                        )
                        output = differential_renderer.render(ascii_grid, term)
                    if output:
                        if developer_run:
                            output_bytes = len(output.encode("utf-8"))
                            write_started = time.perf_counter_ns()
                            print(output, end="", flush=True)
                            render_span["attributes"].update(
                                {
                                    "output_bytes": output_bytes,
                                    "terminal_write_ms": (
                                        time.perf_counter_ns() - write_started
                                    )
                                    / 1_000_000,
                                }
                            )
                        else:
                            print(output, end="", flush=True)
                    key = term.inkey(timeout=0)
                    if key in ("q", "Q", "\x1b"):
                        should_break = True
                        break
                    if key == " ":
                        s = time.time()
                        if developer_run:
                            developer_run.log("Playback paused", event="playback.paused")
                        pause_event.clear()
                        while True:
                            key = term.inkey(timeout=0)
                            if key in (" ", "q", "Q", "\x1b"):
                                if key in ("q", "Q", "\x1b"):
                                    should_break = True
                                pause_event.set()
                                time_paused += time.time() - s
                                if developer_run:
                                    developer_run.log("Playback resumed", event="playback.resumed")
                                break
                            time.sleep(0.01)
    except KeyboardInterrupt:
        if developer_run:
            developer_run.log("Playback interrupted", level="warning", event="playback.interrupted")
    finally:
        stop_event.set()
        demux_pause_event.set()

        while True:
            try:
                video_queue.get_nowait()
            except queue.Empty:
                break

        if not args.no_audio:
            stream = state.get("stream")
            if stream is not None:
                try:
                    stream.abort()
                except Exception:
                    pass
            pause_event.set()
            while True:
                try:
                    audio_queue.get_nowait()
                except queue.Empty:
                    break
            audio_queue.put(None)
            if audio_thread is not None:
                audio_thread.join(timeout=1)
        if demux_thread is not None:
            demux_thread.join(timeout=1)
        if demux_thread is None or not demux_thread.is_alive():
            container.close()
        if developer_run:
            developer_run.log("Playback finished", event="playback.finished")


def main(argv=None):
    args = parse_args(argv)
    if args.diagnostics:
        with DeveloperRun(
            f"Playback: {args.video_path.name}",
            output_dir=args.diagnostics_dir,
            tags={"input": str(args.video_path)},
        ) as developer_run:
            return _play(args, developer_run)
    return _play(args)


if __name__ == "__main__":
    main()
