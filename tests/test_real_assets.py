from pathlib import Path

import av
import pytest


ASSETS = Path(__file__).resolve().parents[1] / "assets"


@pytest.mark.parametrize("filename", ["badapple.mov", "oiia_cat.mp4"])
def test_supplied_asset_decodes_video_and_audio(filename):
    media_path = ASSETS / filename
    if not media_path.is_file():
        pytest.skip(f"Optional local media fixture is missing: {media_path}")

    with av.open(str(media_path)) as container:
        assert container.streams.video
        assert container.streams.audio
        video_stream = container.streams.video[0]
        assert video_stream.codec_context.width > 0
        assert video_stream.codec_context.height > 0
        video_frame = next(container.decode(video=0))
        assert video_frame.width == video_stream.codec_context.width
        assert video_frame.height == video_stream.codec_context.height

    with av.open(str(media_path)) as container:
        audio_frame = next(container.decode(audio=0))
        assert audio_frame.samples > 0
        assert audio_frame.sample_rate > 0
