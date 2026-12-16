from blessed import Terminal

# Below these dimensions the centered ASCII grid is not legible.
MIN_COLS = 24
MIN_ROWS = 10


def check_viewport_guard(term: Terminal) -> tuple[bool, str]:
    """Checks if the terminals dimentions meet the minimal requirements
    for displaying the ASCII video frames."""
    if term.width < MIN_COLS or term.height < MIN_ROWS:
        msg = f"Terminal size is too small. Minimum size is {MIN_COLS}x{MIN_ROWS}."
        return False, msg
    return True, ""


def render_too_small_warning(term: Terminal, msg: str):
    """Prints the 'terminal too small warning' when the terminal is too small."""
    # Center the message: about half the rows above it, the remainder
    # below, and spaces split evenly on either side. Multiplying a string
    # by a negative count yields '', so an oversized message is safe.
    pad_top = "\n" * (term.height // 2)
    pad_bottom = "\n" * (term.height - (len(pad_top) + 1))
    pad_left = " " * ((term.width - len(msg)) // 2)
    pad_right = " " * (term.width - (len(pad_left) + len(msg)))
    print(f"{pad_top}{pad_left}{msg}{pad_right}{pad_bottom}")
