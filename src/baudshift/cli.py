import queue
import threading
import time

import av
import numpy as np
import sounddevice as sd
from av.audio.resampler import AudioResampler
from av.video.reformatter import VideoReformatter
from blessed import Terminal

MIN_COLS = 24
MIN_ROWS = 10

audio_start_time = None
container = av.open("video/Bad apple.webm")
v_stream = container.streams.video[0]


fps = float(v_stream.average_rate)
reformatter = VideoReformatter()
ramp = " .'^\",:;Il!i><~+_-?][}{1)(|\\/tfjrxnuvczXYUJCLQ0OZmwqpdbkhao*#MW&8%B@$"
lookup = np.array([ramp[i * len(ramp) // 256] for i in range(256)])
term = Terminal()

effective_aspect = (v_stream.height / v_stream.width) * 0.5
render_width = int(min(term.width, term.height / effective_aspect))
render_height = int(render_width * effective_aspect)

video_packet_queue = queue.Queue()
audio_packet_queue = queue.Queue()

pause_event = threading.Event()
pause_event.set()


def demux_worker():
    container = av.open("video/Bad apple.webm")
    for packet in container.demux():
        if packet.stream.type == "video":
            video_packet_queue.put(packet)
        elif packet.stream.type == "audio":
            audio_packet_queue.put(packet)
    video_packet_queue.put(None)
    audio_packet_queue.put(None)


demux_thread = threading.Thread(target=demux_worker, daemon=True)
demux_thread.start()


devices = sd.query_devices()
device_sample_rate = devices[sd.default.device[1]]["default_samplerate"]


def play_audio():
    try:
        global audio_start_time
        resampler = AudioResampler(format="flt", layout="mono", rate=device_sample_rate)

        with sd.OutputStream(
            samplerate=device_sample_rate, channels=1, dtype="float32"
        ) as stream:
            audio_start_time = time.time()
            while True:
                pause_event.wait()
                packet = audio_packet_queue.get()
                if packet is None:
                    break
                for a_frame in packet.decode():
                    for r_frame in resampler.resample(a_frame):
                        stream.write(r_frame.to_ndarray().T)
    except KeyboardInterrupt:
        pass
    except sd.PortAudioError:
        pass


audio_thread = threading.Thread(target=play_audio, daemon=True)
audio_thread.start()

should_break = False
time_paused = 0

try:
    with term.fullscreen(), term.hidden_cursor(), term.cbreak():
        while True:
            if should_break:
                break
            packet = video_packet_queue.get()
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
                scaled_frame = reformatter.reformat(
                    v_frame, width=render_width, height=render_height, format="gray"
                )
                luma_grid = scaled_frame.to_ndarray(format="gray")

                ascii_grid = "\n".join(["".join(row) for row in lookup[luma_grid]])
                if term.width < MIN_COLS or term.height < MIN_ROWS:
                    msg = f"Terminal size is too small. Minimum size is {MIN_COLS}x{MIN_ROWS}."
                    print(
                        f"{'\n' * (term.height // 2) + ' ' * ((term.width - len(msg)) // 2)}{msg}",
                        flush=True,
                    )
                    break
                print(term.move_xy(0, 0) + ascii_grid, end="", flush=True)
                key = term.inkey(timeout=0)
                if key in ("q", "Q", "\x1b"):
                    should_break = True
                    break
                if key == " ":
                    s = time.time()
                    pause_event.clear()
                    while True:
                        key = term.inkey(timeout=0)
                        if key in (" ", "q", "Q", "\x1b"):
                            if key in ("q", "Q", "\x1b"):
                                should_break = True
                            pause_event.set()
                            time_paused += time.time() - s
                            break
                        time.sleep(0.01)

except KeyboardInterrupt:
    pass
