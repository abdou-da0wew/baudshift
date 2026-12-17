import av
import numpy as np
from av.video.reformatter import VideoReformatter

from baudshift.video.renderer import (
    _luma_from_rgb,
    calculate_render_dimensions,
    create_ascii_lookup,
    render_ascii_frame,
)


def test_calculate_render_dimensions_default():
    """Default dimensions should fit within terminal bounds."""
    class FakeStream:
        width = 1920
        height = 1080

    class FakeTerm:
        width = 80
        height = 24

    width, height = calculate_render_dimensions(FakeTerm(), FakeStream(), None, None, None)
    assert width > 0
    assert height > 0
    assert width <= FakeTerm.width
    assert height <= FakeTerm.height


def test_calculate_render_dimensions_explicit():
    """Explicit width/height should be respected."""
    class FakeStream:
        width = 1920
        height = 1080

    class FakeTerm:
        width = 80
        height = 24

    width, height = calculate_render_dimensions(FakeTerm(), FakeStream(), 40, 20, None)
    assert width == 40
    assert height == 20


def test_create_ascii_lookup_length():
    """Lookup should have 256 entries for all byte values."""
    lookup = create_ascii_lookup(" .:-=+*#%@")
    assert len(lookup) == 256


def test_create_ascii_lookup_extreme_values():
    """Darkest maps to first char, brightest to last char."""
    ramp = " .:-=+*#%@"
    lookup = create_ascii_lookup(ramp)
    assert lookup[0] == ramp[0]
    assert lookup[255] == ramp[-1]


class FakeColor:
    def __init__(self, red, green, blue):
        self.sequence = f"\x1b[38;2;{red};{green};{blue}m"

    def __call__(self, text):
        return f"{self.sequence}{text}\x1b[39m"


class FakeColorTerminal:
    width = 16
    height = 10

    @staticmethod
    def color_rgb(red, green, blue):
        return FakeColor(red, green, blue)


def make_frame():
    pixels = np.zeros((16, 16, 3), dtype=np.uint8)
    pixels[:, :8, 0] = 255
    pixels[:, 8:, 2] = 255
    pixels[::2, ::2, 1] = 128
    return av.VideoFrame.from_ndarray(pixels, format="rgb24")


def test_render_ascii_frame_produces_fixed_size_grayscale_grid():
    frame = make_frame()
    output = render_ascii_frame(
        frame,
        VideoReformatter(),
        render_width=8,
        render_height=4,
        lookup=create_ascii_lookup(" .:-=+*#%@"),
        term=FakeColorTerminal(),
        title=None,
        color=False,
    )

    rows = output.splitlines()
    assert len(rows) == FakeColorTerminal.height
    assert rows[:3] == [" " * FakeColorTerminal.width] * 3
    assert all(len(row) == FakeColorTerminal.width for row in rows)
    assert rows[-3:] == [" " * FakeColorTerminal.width] * 3


def test_render_ascii_frame_emits_truecolor_sequences():
    output = render_ascii_frame(
        make_frame(),
        VideoReformatter(),
        render_width=8,
        render_height=4,
        lookup=create_ascii_lookup(" █"),
        term=FakeColorTerminal(),
        title=None,
        color=True,
        color_depth="truecolor",
    )

    assert "\x1b[38;2;" in output
    assert "\x1b[39m" in output


def test_render_ascii_frame_renders_path_title():
    output = render_ascii_frame(
        make_frame(),
        VideoReformatter(),
        render_width=8,
        render_height=4,
        lookup=create_ascii_lookup(" ."),
        term=FakeColorTerminal(),
        title="fixture.mkv",
        color=False,
    )

    assert "fixture.mkv" in output





def test_render_ascii_frame_uses_256_color_palette_by_default():
    output = render_ascii_frame(
        make_frame(),
        VideoReformatter(),
        render_width=8,
        render_height=4,
        lookup=create_ascii_lookup(" █"),
        term=FakeColorTerminal(),
        title=None,
        color=True,
    )

    assert "\x1b[38;5;" in output
    assert "\x1b[39m" in output


def test_calculate_render_dimensions_preserves_full_terminal_size():
    class FakeStream:
        width = 1280
        height = 720

    class FakeTerm:
        width = 400
        height = 120

    width, height = calculate_render_dimensions(
        FakeTerm(), FakeStream(), None, None, None
    )

    assert (width, height) == (400, 112)


def test_luma_conversion_does_not_overflow_bright_pixels():
    rgb = np.array(
        [[[255, 255, 255], [255, 0, 0], [0, 255, 0], [0, 0, 255]]],
        dtype=np.uint8,
    )

    assert _luma_from_rgb(rgb).tolist() == [[255, 76, 150, 29]]


def test_color_renderer_preserves_unicode_ramp_characters():
    pixels = np.full((4, 8, 3), 255, dtype=np.uint8)
    frame = av.VideoFrame.from_ndarray(pixels, format="rgb24")
    output = render_ascii_frame(
        frame,
        VideoReformatter(),
        render_width=8,
        render_height=4,
        lookup=create_ascii_lookup(" █"),
        term=FakeColorTerminal(),
        title=None,
        color=True,
    )

    assert "█" in output
