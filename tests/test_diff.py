from baudshift.terminal.diff import DifferentialRenderer


class FakeTerminal:
    def __init__(self, width=8, height=2):
        self.width = width
        self.height = height
        self.clear = "<CLEAR>"
        self.normal = "<NORMAL>"

    @staticmethod
    def move_xy(x, y):
        return f"<{x},{y}>"


def test_first_frame_repaints_entire_terminal():
    renderer = DifferentialRenderer()
    term = FakeTerminal(width=5, height=2)

    output = renderer.render("abcde\nfghij", term)

    assert output == "<NORMAL><CLEAR><0,0>abcde\nfghij"


def test_identical_frame_emits_nothing():
    renderer = DifferentialRenderer()
    term = FakeTerminal(width=5, height=1)
    renderer.render("abcde", term)

    assert renderer.render("abcde", term) == ""


def test_single_cell_change_emits_only_that_cell():
    renderer = DifferentialRenderer()
    term = FakeTerminal(width=5, height=1)
    renderer.render("abcde", term)

    output = renderer.render("abXde", term)

    assert output == "<2,0>X"


def test_small_unchanged_gap_is_merged_into_one_span():
    renderer = DifferentialRenderer(merge_gap=1)
    term = FakeTerminal(width=5, height=1)
    renderer.render("abcde", term)

    output = renderer.render("aXcYe", term)

    assert output == "<1,0>XcY"


def test_large_unchanged_gap_uses_separate_spans():
    renderer = DifferentialRenderer(merge_gap=1)
    term = FakeTerminal(width=7, height=1)
    renderer.render("abcdefg", term)

    output = renderer.render("XbcdeYg", term)

    assert output == "<0,0>X<5,0>Y"


def test_color_transitions_are_restored_between_cells():
    renderer = DifferentialRenderer()
    term = FakeTerminal(width=2, height=1)
    red = "\x1b[38;2;255;0;0m"
    blue = "\x1b[38;2;0;0;255m"
    reset = "\x1b(B\x1b[m"

    renderer.render(f"{red}R{reset}G", term)
    output = renderer.render(f"{blue}R{reset}G", term)

    assert output == f"<0,0>{blue}R<NORMAL>"


def test_dense_ansi_row_is_diffed_at_row_granularity():
    renderer = DifferentialRenderer()
    term = FakeTerminal(width=6, height=2)

    def colored_row(changed_color):
        parts = []
        for index in range(6):
            red = 255 if index == changed_color else 10
            parts.append(f"\x1b[38;2;{red};20;30mX\x1b[39m")
        return "".join(parts)

    previous = colored_row(-1) + "\nstable"
    current = colored_row(3) + "\nstable"
    renderer.render(previous, term)

    output = renderer.render(current, term)

    assert output == f"<0,0>{current.splitlines()[0]}<NORMAL>"


def test_terminal_resize_forces_clear_and_full_repaint():
    renderer = DifferentialRenderer()
    term = FakeTerminal(width=3, height=1)
    renderer.render("abc", term)

    term.width = 4
    output = renderer.render("wxyz", term)

    assert output == "<NORMAL><CLEAR><0,0>wxyz"


def test_shorter_rows_clear_stale_cells():
    renderer = DifferentialRenderer()
    term = FakeTerminal(width=4, height=1)
    renderer.render("abcd", term)

    output = renderer.render("a", term)

    assert output == "<1,0>   "


def test_reset_forces_full_repaint():
    renderer = DifferentialRenderer()
    term = FakeTerminal(width=3, height=1)
    renderer.render("abc", term)
    renderer.reset()

    assert renderer.render("abc", term) == "<NORMAL><CLEAR><0,0>abc"


def test_negative_merge_gap_is_rejected():
    try:
        DifferentialRenderer(merge_gap=-1)
    except ValueError as exc:
        assert "merge_gap" in str(exc)
    else:
        raise AssertionError("negative merge_gap should be rejected")
