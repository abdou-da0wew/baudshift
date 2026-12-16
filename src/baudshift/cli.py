import argparse
import queue
import threading
import time
from pathlib import Path

import av
from av.video.reformatter import VideoReformatter
from blessed import Terminal

from baudshift.audio.output import setup_audio_stream, start_audio_player
from baudshift.media.decoder import start_demux_worker
from baudshift.terminal.viewport import check_viewport_guard, render_too_small_warning
from baudshift.video.renderer import (
    calculate_render_dimensions,
    create_ascii_lookup,
    render_ascii_frame,
)

# Defined for CLI-level failures, but no current code path raises it: errors
# are reported by printing or by letting a worker thread exit instead.
class BaudShiftError(Exception):
    def __init__(self, message, code):
        super().__init__(message)
        self.message = message
        self.code = code

    def __str__(self):
        return super().__str__()


def main():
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
    # Dark-to-light character ramp: index 0 is the darkest pixel, the last
    # character the brightest.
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

    args = arg_parser.parse_args()

    video_path = Path(args.video_path)

    container = av.open(video_path)
    v_stream = container.streams.video[0]

    fps = float(v_stream.average_rate)
    reformatter = VideoReformatter()
    lookup = create_ascii_lookup(args.ramp)
    term = Terminal()

    # Bounded queues provide backpressure: if a consumer falls behind, the
    # demuxer blocks instead of buffering unbounded packets in memory.
    # The queues carry encoded packets; video is decoded here, audio in the
    # player thread.
    video_queue = queue.Queue(100)
    audio_queue = queue.Queue(100)

    # Gate the demux worker before it forwards packets to those queues.
    # Note this is distinct from pause_event below: the Space-key pause does
    # not stop demuxing, which is merely backpressured when queues fill.
    demux_pause_event = threading.Event()
    demux_pause_event.set()

    # Shared shutdown signal; releasing it wakes threads blocked on waits.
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

    # Shared with the audio thread: it publishes the moment the device opened
    # and the stream handle so video can be paced and the stream aborted.
    state = {"audio_start_time": None, "stream": None}

    if not args.no_audio:
        device_sample_rate = setup_audio_stream()
        audio_thread, state = start_audio_player(
            audio_queue, device_sample_rate, pause_event, state, stop_event
        )

        # The player thread sets this only after the output device opens, so
        # all video pacing is measured from the first audible sample.
        # Known issue: if opening the device fails, this wait never ends
        # (see docs/audio-device-startup.md).
        while state["audio_start_time"] is None:
            time.sleep(0.05)
        audio_start_time = state["audio_start_time"]

    else:
        state["audio_start_time"] = time.time()
        audio_start_time = state["audio_start_time"]

    should_break = False
    # Wall-clock time spent paused, subtracted below so video does not jump
    # ahead when playback resumes.
    time_paused = 0

    try:
        with term.fullscreen(), term.hidden_cursor(), term.cbreak():
            while True:
                if should_break:
                    break

                # None is the demuxer's end-of-stream sentinel.
                packet = video_queue.get()
                if packet is None:
                    break
                # One packet can hold more than one frame.
                for v_frame in packet.decode():
                    while audio_start_time is None:
                        time.sleep(0.01)
                    # Convert the presentation timestamp from stream time-base
                    # units to seconds for wall-clock comparison.
                    target_sec = float(v_frame.pts * v_stream.time_base)
                    elapsed_audio = time.time() - audio_start_time - time_paused

                    # Skip frames that are already more than one frame period
                    # late; showing them would only compound the delay.
                    if target_sec < elapsed_audio - (1 / fps):
                        continue
                    # Sleep in small slices: this keeps pause/quit input
                    # responsive and avoids overshooting the target time.
                    while True:
                        elapsed_audio = time.time() - audio_start_time - time_paused
                        diff = target_sec - elapsed_audio
                        if diff <= 0:
                            break
                        time.sleep(min(diff, 0.02))

                    render_width, render_height = calculate_render_dimensions(
                        term, v_stream, args.width, args.height, args.title
                    )

                    # A terminal below the minimum size cannot show a useful
                    # frame; warn once and stop playback.
                    is_valid, msg = check_viewport_guard(term)
                    if not is_valid:
                        render_too_small_warning(term, msg)
                        break
                    # Resolve the AUTO sentinel to the video path on first use.
                    if args.title == "AUTO":
                        args.title = str(video_path)
                    ascii_grid = render_ascii_frame(
                        v_frame,
                        reformatter,
                        render_width,
                        render_height,
                        lookup,
                        term,
                        args.title,
                        args.color,
                    )

                    # Rewriting from (0, 0) covers the previous frame; the
                    # renderer pads rows to full width to erase stale cells.
                    print(term.move_xy(0, 0) + ascii_grid, end="", flush=True)
                    key = term.inkey(timeout=0)
                    # q/Q/Escape quits immediately; Space pauses audio by
                    # gating the player thread and pauses video by holding
                    # this loop until another key is pressed.
                    if key in ("q", "Q", "\x1b"):
                        should_break = True
                        break
                    if key == " ":
                        s = time.time()
                        pause_event.clear()
                        while True:
                            key = term.inkey(timeout=0)
                            if key in (" ", "q", "Q", "\x1b"):
                                # Quit keys are still honored while paused.
                                if key in ("q", "Q", "\x1b"):
                                    should_break = True
                                # Record the pause so the video clock can be
                                # shifted forward by the same amount.
                                pause_event.set()
                                time_paused += time.time() - s
                                break
                            time.sleep(0.01)
    except KeyboardInterrupt:
        pass
    finally:
        # Signal shutdown first, then drain the bounded queues so no worker
        # is left blocked inside put() while we wait for it to join.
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
                    # Interrupt a blocking write() before joining the thread.
                    stream.abort()
                except Exception:
                    pass
            # Let a paused player proceed to the sentinel below.
            pause_event.set()
            while True:
                try:
                    audio_queue.get_nowait()
                except queue.Empty:
                    break
            # The demuxer also sends this sentinel, but adding one here
            # guarantees the player exits even if the demuxer died early.
            audio_queue.put(None)
            if audio_thread is not None:
                audio_thread.join(timeout=1)
        if demux_thread is not None:
            demux_thread.join(timeout=1)
        # Only close the input after its demux thread is gone, so no worker
        # can touch a closed container.
        if demux_thread is None or not demux_thread.is_alive():
            container.close()


if __name__ == "__main__":
    main()
