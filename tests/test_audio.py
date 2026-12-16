import os
from pathlib import Path

import av
import numpy as np
import pytest


ASSET = Path(__file__).resolve().parents[1] / "assets" / "oiia_cat.mp4"


@pytest.mark.audio_hardware
def test_decoded_media_audio_reaches_a_real_portaudio_output():
    if os.environ.get("BAUDSHIFT_TEST_AUDIO") != "1":
        pytest.skip("Set BAUDSHIFT_TEST_AUDIO=1 to run the real audio hardware test.")

    import sounddevice as sd
    from av.audio.resampler import AudioResampler

    if not ASSET.is_file():
        pytest.skip(f"Local audio fixture is missing: {ASSET}")

    with av.open(str(ASSET)) as container:
        assert container.streams.audio, f"No audio stream in {ASSET}"
        audio_stream = container.streams.audio[0]
        decoded_frames = []
        audio_started = False

        for packet in container.demux(audio_stream):
            for frame in packet.decode():
                frame_samples = frame.to_ndarray()
                peak = float(np.max(np.abs(frame_samples))) if frame_samples.size else 0.0
                if not audio_started:
                    if peak <= 1e-4:
                        continue
                    audio_started = True

                decoded_frames.append(frame)
                if len(decoded_frames) >= 10:
                    break

            if len(decoded_frames) >= 10:
                break

    assert decoded_frames, "The real media asset did not contain non-silent audio frames."

    pulse_host_api = next(
        (api for api in sd.query_hostapis() if api["name"] == "PulseAudio"),
        None,
    )
    assert pulse_host_api is not None, "PortAudio did not expose its PulseAudio host API."
    output_device = pulse_host_api["default_output_device"]
    assert output_device is not None and output_device >= 0
    device_info = sd.query_devices(output_device)
    assert device_info["max_output_channels"] >= 1

    sample_rate = int(device_info["default_samplerate"])
    resampler = AudioResampler(format="flt", layout="mono", rate=sample_rate)
    output_frames = []
    for frame in decoded_frames:
        output_frames.extend(resampler.resample(frame))
    output_frames.extend(resampler.resample(None))

    frames_written = 0
    peak_output = 0.0
    with sd.OutputStream(
        device=output_device,
        samplerate=sample_rate,
        channels=1,
        dtype="float32",
    ) as output:
        for frame in output_frames:
            samples = np.ascontiguousarray(frame.to_ndarray().T, dtype=np.float32)
            samples *= 0.1
            if not samples.size:
                continue
            assert np.isfinite(samples).all()
            peak_output = max(peak_output, float(np.max(np.abs(samples))))
            output.write(samples)
            frames_written += len(samples)

        assert output.active
        assert not output.closed

    assert frames_written > 0
    assert peak_output > 1e-5
    assert output.closed
    assert not output.active
