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
from baudshift.terminal.viewport import check_veiwport_guard, render_too_small_warning
from baudshift.video.renderer import (
    calculate_render_dimentions,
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


def main():
    arg_parser = argparse.ArgumentParser(
        description="Play a video in the terminal in the form of ASCII."
    )
    arg_parser.add_argument("video_path", type=str, help="Path to the video file.")

    arg_parser.add_argument(
        "-n", "--no-audio", action="store_true", help="Disable audio playback."
    )
    arg_parser.add_argument(
        "-c", "--color", action="store_true", help="Display colored ASCII"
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
        "-r",
        "--ramp",
        type=str,
        default=" .:-=+*#%@",
        help="Ramp of characters for ASCII output.",
    )

    args = arg_parser.parse_args()

    video_path = Path(args.video_path)

    container = av.open(video_path)
    v_stream = container.streams.video[0]

    fps = float(v_stream.average_rate)
    reformatter = VideoReformatter()
    lookup = create_ascii_lookup(args.ramp)
    term = Terminal()

    video_queue = queue.Queue()
    audio_queue = queue.Queue()

    demux_thread = start_demux_worker(video_path, video_queue, audio_queue)

    pause_event = threading.Event()
    pause_event.set()

    state = {"audio_start_time": None}

    if not args.no_audio:
        device_sample_rate = setup_audio_stream()
        audio_thread, state = start_audio_player(
            audio_queue, device_sample_rate, pause_event, state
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

                    if target_sec < elapsed_audio - (1 / fps):  # NOTE: something?
                        continue
                    while True:
                        elapsed_audio = time.time() - audio_start_time - time_paused
                        diff = target_sec - elapsed_audio
                        if diff <= 0:
                            break
                        time.sleep(min(diff, 0.02))

                    render_weidth, render_height = calculate_render_dimentions(
                        term, v_stream, args.width, args.height
                    )

                    is_valid, msg = check_veiwport_guard(term)
                    if not is_valid:
                        render_too_small_warning(term, msg)
                        break

                    ascii_grid = render_ascii_frame(
                        v_frame, reformatter, render_weidth, render_height, lookup, term
                    )

                    print(term.move_xy(0, 0) + ascii_grid, end="", flush=True)
                    key = term.inkey(timeout=0)
                    if key in ("q", "Q", "\x1b"):
                        should_break = True
                        if not args.no_audio:
                            while True:
                                try:
                                    audio_queue.get_nowait()
                                except queue.Empty:
                                    break
                            audio_queue.put(None)
                            audio_thread.join()
                        demux_thread.join()
                        break
                    if key == " ":
                        s = time.time()
                        pause_event.clear()
                        while True:
                            key = term.inkey(timeout=0)
                            if key in (" ", "q", "Q", "\x1b"):
                                if key in ("q", "Q", "\x1b"):
                                    should_break = True
                                    if not args.no_audio:
                                        while True:
                                            try:
                                                audio_queue.get_nowait()
                                            except queue.Empty:
                                                break
                                        audio_queue.put(None)
                                        audio_thread.join()
                                    demux_thread.join()
                                pause_event.set()
                                time_paused += time.time() - s
                                break
                            time.sleep(0.01)
    except KeyboardInterrupt:
        if not args.no_audio:
            while not args.no_audio:
                try:
                    audio_queue.get_nowait()
                except queue.Empty:
                    break
            audio_queue.put(None)
            demux_thread.join()
            audio_thread.join()
    finally:
        container.close()


if __name__ == "__main__":
    main()
