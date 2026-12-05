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

container = av.open("video/Bad apple.webm")
v_stream = container.streams.video[0]

if container.streams.audio is not None:
    a_stream = container.streams.audio[0]
else:
    a_stream = None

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


def demux_worker():
    container = av.open("video/Bad apple.webm")
    for packet in container.demux():
        if packet.stream.type == "video":
            video_packet_queue.put(packet)
        elif packet.stream.type == "audio":
            audio_packet_queue.put(packet)
    video_packet_queue.put(None)
    audio_packet_queue.put(None)


demux_thread = threading.Thread(target=demux_worker)
demux_thread.start()


devices = sd.query_devices()
default_output_idx = sd.default.device[1]
device_info = devices[default_output_idx]
device_sample_rate = device_info["default_samplerate"]


def play_audio():
    resampler = AudioResampler(format="flt", layout="mono", rate=device_sample_rate)

    with sd.OutputStream(
        samplerate=device_sample_rate, channels=1, dtype="float32"
    ) as stream:
        while True:
            packet = audio_packet_queue.get()
            if packet is None:
                break
            for a_frame in packet.decode():
                for r_frame in resampler.resample(a_frame):
                    stream.write(r_frame.to_ndarray().T)


audio_thread = threading.Thread(target=play_audio, daemon=True)
audio_thread.start()

try:
    with term.fullscreen(), term.hidden_cursor(), term.cbreak():
        while True:
            packet = video_packet_queue.get()
            if packet is None:
                break
            for v_frame in packet.decode():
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
                key = term.inkey(timeout=1 / fps)
                if key in ("q", "Q", "\x1b"):
                    break
                if key == " ":
                    term.inkey()

except KeyboardInterrupt:
    pass
