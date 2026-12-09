import queue
import threading
import time
from typing import Any

import sounddevice as sd
from av.audio.resampler import AudioResampler


def setup_audio_stream():
    """Querys the audio devices and returns the default sample rate."""
    devices = sd.query_devices()
    device_sample_rate = devices[sd.default.device[1]]["default_samplerate"]
    return device_sample_rate


def start_audio_player(
    audio_queue: queue.Queue,
    device_sample_rate: float,
    pause_event: threading.Event,
    state: dict[str, Any],
):

    def play_audio():
        try:
            resampler = AudioResampler(
                format="flt", layout="mono", rate=int(device_sample_rate)
            )

            with sd.OutputStream(
                samplerate=device_sample_rate, channels=1, dtype="float32"
            ) as stream:
                state["audio_start_time"] = time.time()
                state["stream"] = stream
                while True:
                    pause_event.wait()
                    packet = audio_queue.get()
                    if packet is None:
                        break
                    for a_frame in packet.decode():
                        for r_frame in resampler.resample(a_frame):
                            stream.write(r_frame.to_ndarray().T)
        except (KeyboardInterrupt, sd.PortAudioError):
            pass

    audio_thread = threading.Thread(target=play_audio)
    audio_thread.start()
    return audio_thread, state
