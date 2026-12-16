# These tests use lightweight fake stream/terminal objects: the helpers
# under test only read a few attributes, so real PyAV/blessed objects are
# unnecessary and would make the tests slower and more fragile.
import numpy as np

from baudshift.video.renderer import (
    calculate_render_dimensions,
    create_ascii_lookup,
)


def test_calculate_render_dimensions_default():
    """Default dimensions should fit within terminal bounds."""
    class FakeStream:
        width = 1920
        height = 1080

    class FakeTerm:
        width = 80
        height = 24

    width, height = calculate_render_dimensions(FakeTerm(), FakeStream(), None, None)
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

    width, height = calculate_render_dimensions(FakeTerm(), FakeStream(), 40, 20)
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
