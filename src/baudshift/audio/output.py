import queue
import threading
import time
from typing import Any

import sounddevice as sd
from av.audio.resampler import AudioResampler


def setup_audio_stream():
    """Querys the audio devices and returns the default sample rate."""
    devices = sd.query_devices()
    # sd.default.device is (input_index, output_index); only the output
    # device matters here. Matching its rate avoids a second resample by
    # PortAudio when samples are written to the stream.
    device_sample_rate = devices[sd.default.device[1]]["default_samplerate"]
    return device_sample_rate


def start_audio_player(
    audio_queue: queue.Queue,
    device_sample_rate: float,
    pause_event: threading.Event,
    state: dict[str, Any],
    stop_event: threading.Event,
):

    # Decoding and playback live on a separate daemon thread so a slow
    # device write cannot stall terminal rendering.
    def play_audio():
        try:
            # Convert decoded audio to mono float32 at the device rate; this
            # is exactly the format the output stream below expects.
            resampler = AudioResampler(
                format="flt", layout="mono", rate=int(device_sample_rate)
            )

            with sd.OutputStream(
                samplerate=device_sample_rate, channels=1, dtype="float32"
            ) as stream:
                # Publish readiness and the stream handle for the main thread:
                # the former anchors video pacing, the latter allows abort()
                # during shutdown. Both happen only after a successful open.
                state["audio_start_time"] = time.time()
                state["stream"] = stream
                while not stop_event.is_set():
                    # wait() returns False on timeout, so shutdown is still
                    # noticed even while playback is paused.
                    if not pause_event.wait(timeout=0.1):
                        continue
                    # A timed get likewise keeps shutdown responsive when no
                    # packets are available.
                    try:
                        packet = audio_queue.get(timeout=0.1)
                    except queue.Empty:
                        continue
                    # End-of-stream sentinel from the demuxer (or from cli's
                    # cleanup path).
                    if packet is None:
                        break
                    for a_frame in packet.decode():
                        for r_frame in resampler.resample(a_frame):
                            # PyAV frames are (channels, samples); sounddevice
                            # expects (samples, channels).
                            stream.write(r_frame.to_ndarray().T)
        except sd.PortAudioError:
            # A device that fails to open is silently ignored here. Since
            # audio_start_time is never set in that case, cli.py's startup
            # wait hangs; see docs/audio-device-startup.md.
            pass

    # Daemon so a stuck device write cannot keep the process alive on exit.
    audio_thread = threading.Thread(target=play_audio, daemon=True)
    audio_thread.start()
    return audio_thread, state
