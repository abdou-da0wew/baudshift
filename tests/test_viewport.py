# A fake terminal with only width/height attributes is enough: the guard
# reads no other terminal capabilities.
from baudshift.terminal.viewport import check_viewport_guard


def test_check_viewport_guard_large_enough():
    """Terminal meeting minimum size should pass."""
    class FakeTerm:
        width = 80
        height = 24

    is_valid, msg = check_viewport_guard(FakeTerm())
    assert is_valid is True
    assert msg == ""


def test_check_viewport_guard_too_narrow():
    """Terminal below minimum columns should fail."""
    class FakeTerm:
        width = 10
        height = 24

    is_valid, msg = check_viewport_guard(FakeTerm())
    assert is_valid is False
    assert "too small" in msg.lower()


def test_check_viewport_guard_too_short():
    """Terminal below minimum rows should fail."""
    class FakeTerm:
        width = 80
        height = 5

    is_valid, msg = check_viewport_guard(FakeTerm())
    assert is_valid is False
    assert "too small" in msg.lower()
