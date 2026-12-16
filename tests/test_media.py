from fractions import Fraction

import av
import numpy as np


def write_synthetic_video(path, frame_count=6, width=64, height=48, fps=12):
    output = av.open(str(path), mode="w", format="matroska")
    stream = output.add_stream("ffv1", rate=fps)
    stream.codec_context.width = width
    stream.codec_context.height = height
    stream.codec_context.pix_fmt = "yuv420p"

    for frame_index in range(frame_count):
        pixels = np.zeros((height, width, 3), dtype=np.uint8)
        pixels[..., 0] = (frame_index * 37) % 256
        pixels[..., 1] = np.arange(width, dtype=np.uint8)[None, :] * 3
        pixels[..., 2] = np.arange(height, dtype=np.uint8)[:, None] * 5

        frame = av.VideoFrame.from_ndarray(pixels, format="rgb24")
        frame.pts = frame_index
        frame.time_base = Fraction(1, fps)

        for packet in stream.encode(frame):
            output.mux(packet)

    for packet in stream.encode():
        output.mux(packet)

    output.close()


def test_synthetic_video_encodes_and_decodes_with_expected_timestamps(tmp_path):
    media_path = tmp_path / "synthetic.mkv"
    write_synthetic_video(media_path, frame_count=8, width=64, height=48, fps=12)

    with av.open(str(media_path)) as container:
        video_stream = container.streams.video[0]
        frames = list(container.decode(video=0))

    assert video_stream.codec_context.width == 64
    assert video_stream.codec_context.height == 48
    assert len(frames) == 8
    assert all(frame.pts is not None for frame in frames)
    assert [frame.pts for frame in frames] == sorted(frame.pts for frame in frames)
