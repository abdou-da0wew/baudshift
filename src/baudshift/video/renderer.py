from pathlib import Path

import av
import numpy as np
from av.video.reformatter import VideoReformatter
from blessed import Terminal


_XTERM_LEVELS = np.array([0, 95, 135, 175, 215, 255], dtype=np.uint8)
_RGB_TO_XTERM_LEVEL = np.abs(
    np.arange(256, dtype=np.int16)[:, None] - _XTERM_LEVELS.astype(np.int16)
).argmin(axis=1).astype(np.uint8)
_XTERM_COLOR_CODES = tuple(
    f"\x1b[38;5;{index}m" for index in range(256)
)
_TRUECOLOR_RESET = "\x1b[39m"


def calculate_render_dimensions(
    term: Terminal,
    v_stream: av.VideoStream,
    args_width: int | None,
    args_height: int | None,
    title: str | Path | None,
) -> tuple[int, int]:
    effective_aspect = (v_stream.height / v_stream.width) * 0.5

    render_width = (
        int(min(term.width, term.height / effective_aspect))
        if args_width is None
        else args_width
    )
    render_height = (
        int(render_width * effective_aspect) if args_height is None else args_height
    )

    if render_height == 0:
        render_height = term.height
    if render_width == 0:
        render_width = term.width
    if title is not None:
        render_height -= 1

    return render_width, render_height


## I LOVE YOU BRO. I DO NOT HAVE ANY IDEA WHY THE PREVIOUS `TRUECOLOR` ENCODER WAS GLOBALLY SORTING COLRS WITH `np.unique`
# AND THEN WAAAALKS COLOUR GROUPS IN PYTHON, AND EVEN OFTEN EMITTING A WHOLE SEPARATE ESCAPE SEQUENCE FOR ALMOST EVERY SINGLE CELL, THEN WE WONDER: Damn.. why does it get too slow when i make the temrinal very big??
# soo in theory :3 the fix is to use a 265colour pallete w/ victorized run detection, which cuts both CPU work & output size while still maintaining full hight & width (AKA FUll res as we want it)

# RN it's 2:22 AM, i still did not test any of this, i hope it works.


# 2:50 AM IT WORKED, IT FUSHING WORKED ... well still too much cpu usage... but MUCH BETTER COMPARED TO WHAT I TWAS
# oiioioiiaoioiaaoiaoiaiia oi oi oi oi oi oii oii oiii oio oo ooo ooo o oo  oooooooooooooooooooooooooooooooooooooooooooooooooooooooo

def create_ascii_lookup(ramp: str) -> np.ndarray:
    return np.array([ramp[i * len(ramp) // 256] for i in range(256)], dtype="<U1")


def _luma_from_rgb(rgb: np.ndarray) -> np.ndarray:
    pixels = rgb.astype(np.uint32, copy=False)
    return (
        pixels[..., 0] * 299
        + pixels[..., 1] * 587
        + pixels[..., 2] * 114
        + 500
    ) // 1000


def _xterm_256_indices(rgb: np.ndarray, luma: np.ndarray) -> np.ndarray:
    channels = _RGB_TO_XTERM_LEVEL[rgb]
    cube_indices = (
        16
        + channels[..., 0].astype(np.uint16) * 36
        + channels[..., 1].astype(np.uint16) * 6
        + channels[..., 2].astype(np.uint16)
    )

    channel_spread = (
        rgb.max(axis=2).astype(np.int16) - rgb.min(axis=2).astype(np.int16)
    )
    gray_indices = 232 + np.clip(
        (luma.astype(np.int16) - 8 + 5) // 10, 0, 23
    )
    gray_indices = np.where(luma < 4, 16, gray_indices)
    return np.where(channel_spread <= 8, gray_indices, cube_indices).astype(
        np.uint8, copy=False
    )


def _encode_color_rows(
    rgb: np.ndarray,
    char_grid: np.ndarray,
    color_depth: str,
    luma: np.ndarray | None = None,
) -> list[str]:
    if color_depth == "256":
        if luma is None:
            luma = _luma_from_rgb(rgb)
        color_indices = _xterm_256_indices(rgb, luma)
    elif color_depth == "truecolor":
        color_indices = (
            (rgb[..., 0].astype(np.uint32) << 16)
            | (rgb[..., 1].astype(np.uint32) << 8)
            | rgb[..., 2].astype(np.uint32)
        )
    else:
        raise ValueError("color_depth must be '256' or 'truecolor'")

    rows: list[str] = []
    for y in range(rgb.shape[0]):
        row_colors = color_indices[y]
        changes = np.empty(row_colors.shape[0], dtype=np.bool_)
        changes[0] = True
        np.not_equal(row_colors[1:], row_colors[:-1], out=changes[1:])
        starts = np.flatnonzero(changes)
        ends = np.empty_like(starts)
        ends[:-1] = starts[1:]
        ends[-1] = row_colors.shape[0]

        # nmpy stores U1 strings as four-byte UTF-32 code points slicing the
        # row bytes avoids building a Python string object for every cell
        row_char_bytes = char_grid[y].tobytes()
        parts: list[str] = []
        if color_depth == "256":
            for start, end in zip(starts, ends):
                parts.append(_XTERM_COLOR_CODES[int(row_colors[start])])
                parts.append(
                    row_char_bytes[start * 4 : end * 4].decode("utf-32-le")
                )
        else:
            for start, end in zip(starts, ends):
                packed = int(row_colors[start])
                red = (packed >> 16) & 0xFF
                green = (packed >> 8) & 0xFF
                blue = packed & 0xFF
                parts.append(f"\x1b[38;2;{red};{green};{blue}m")
                parts.append(
                    row_char_bytes[start * 4 : end * 4].decode("utf-32-le")
                )

        parts.append(_TRUECOLOR_RESET)
        rows.append("".join(parts))

    return rows


def render_ascii_frame(
    v_frame: av.VideoFrame,
    reformatter: VideoReformatter,
    render_width: int,
    render_height: int,
    lookup: np.ndarray,
    term: Terminal,
    title: str | Path | None,
    color: bool = False,
    color_depth: str = "256",
) -> str:
    if color:
        scaled_frame = reformatter.reformat(
            v_frame, width=render_width, height=render_height, format="rgb24"
        )
        rgb_grid = scaled_frame.to_ndarray(format="rgb24")
        luma_grid = _luma_from_rgb(rgb_grid).astype(np.uint8)
        char_grid = lookup[luma_grid].astype("<U1", copy=False)
    else:
        scaled_frame = reformatter.reformat(
            v_frame, width=render_width, height=render_height, format="gray"
        )
        luma_grid = scaled_frame.to_ndarray(format="gray")
        char_grid = lookup[luma_grid].astype("<U1", copy=False)

    h_pad = " " * max(0, (term.width - render_width) // 2)
    if title is not None:
        v_pad_newlines = 1 + (term.height - 1 - render_height) // 2
    else:
        v_pad_newlines = (term.height - render_height) // 2
    # Every padding row spans the full terminal width. This erases stale
    # characters when a previous frame was larger or the terminal was resized.
    v_pad = (" " * term.width + "\n") * max(0, v_pad_newlines)
    right_padding = " " * max(0, term.width - (render_width + len(h_pad)))

    if color:
        rows = _encode_color_rows(rgb_grid, char_grid, color_depth, luma_grid)
        rows = [h_pad + row + right_padding for row in rows]
    else:
        rows = [
            h_pad + row.tobytes().decode("utf-32-le") + right_padding
            for row in char_grid
        ]

    # Clear the bottom too: after a terminal shrink, a shorter frame must not
    # leave remnants of the previous frame below the newly rendered image.
    lines_used = v_pad_newlines + len(rows) + (1 if title is not None else 0)
    blank_rows = max(0, term.height - lines_used)
    ascii_grid = (
        v_pad
        + "\n".join(rows)
        + "".join("\n" + (" " * term.width) for _ in range(blank_rows))
    )
    if title is not None:
        if isinstance(title, str):
            if len(title) > term.width:
                title_str = title[: term.width - 3] + "..."
            else:
                h_pad = (term.width - len(title)) // 2
                title_str = (
                    ("-" * max(0, h_pad - 1))
                    + " "
                    + title
                    + " "
                    + "-" * (term.width - (h_pad + len(title)) - 1)
                )
        else:
            suffix = title.suffix
            stem = title.stem
            title = title.name
            if len(title) > term.width:
                title_str = (
                    stem[: term.width - len(suffix) - 6] + "..." + stem[-1:-4] + suffix
                )
            else:
                h_pad = (term.width - len(title)) // 2
                title_str = (
                    ("-" * max(0, h_pad - 1))
                    + " "
                    + title
                    + " "
                    + "-" * (term.width - (h_pad + len(title)) - 1)
                )
        ascii_grid = title_str + "\n" + ascii_grid

    return ascii_grid
