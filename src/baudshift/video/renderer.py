from itertools import groupby
from pathlib import Path

import av
import numpy as np
from av.video.reformatter import VideoReformatter
from blessed import Terminal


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


def create_ascii_lookup(ramp: str) -> np.ndarray:
    return np.array([ramp[i * len(ramp) // 256] for i in range(256)])


def render_ascii_frame(
    v_frame: av.VideoFrame,
    reformatter: VideoReformatter,
    render_width: int,
    render_height: int,
    lookup: np.ndarray,
    term: Terminal,
    title: str | Path | None,
    color: bool = False,
) -> str:
    ascii_grid = ""
    if not color:
        scaled_frame = reformatter.reformat(
            v_frame, width=render_width, height=render_height, format="gray"
        )
        luma_grid = scaled_frame.to_ndarray(format="gray")

        h_pad = " " * ((term.width - render_width) // 2)
        if title is not None:
            v_pad_newlines = 1 + (term.height - 1 - render_height) // 2
        else:
            v_pad_newlines = (term.height - render_height) // 2
        v_pad = "\n" * v_pad_newlines

        ascii_grid = v_pad + "\n".join(
            [
                h_pad + "".join(row) + " " * (term.width - (render_width + len(h_pad)))
                for row in lookup[luma_grid]
            ]
        )
    else:
        scaled_frame = reformatter.reformat(
            v_frame, width=render_width, height=render_height, format="rgb24"
        )
        rgb_grid = scaled_frame.to_ndarray(format="rgb24")

        luma_grid = np.dot(rgb_grid[..., :3], [0.299, 0.587, 0.114])
        luma_grid = np.clip(luma_grid, 0, 255).astype(int)
        char_grid = lookup[luma_grid]

        h_pad = " " * ((term.width - render_width) // 2)
        if title is not None:
            v_pad_newlines = 1 + (term.height - 1 - render_height) // 2
        else:
            v_pad_newlines = (term.height - render_height) // 2
        v_pad = (" " * term.width + "\n") * v_pad_newlines

        rows = []
        rgb = rgb_grid[..., :3]
        # Pack each RGB triple into one uint32 so np.unique runs as a fast
        # 1-D sort. The axis=0 variant holds the GIL for tens of ms and
        # starves the audio thread.
        packed = (
            (rgb[..., 0].astype(np.uint32) << 16)
            | (rgb[..., 1].astype(np.uint32) << 8)
            | rgb[..., 2]
        )
        unique_packed, inverse = np.unique(packed, return_inverse=True)
        unique_colors = np.stack(
            (
                (unique_packed >> 16) & 0xFF,
                (unique_packed >> 8) & 0xFF,
                unique_packed & 0xFF,
            ),
            axis=1,
        )
        escape_strings = [term.color_rgb(*map(int, c)) for c in unique_colors]
        inverse = inverse.reshape(render_height, render_width)

        for y in range(render_height):
            row_parts = []
            for color_idx, group in groupby(
                range(render_width), key=lambda x: int(inverse[y, x])
            ):
                chars = "".join(char_grid[y, x] for x in group)
                row_parts.append(escape_strings[color_idx](chars))
            rows.append(
                h_pad
                + "".join(row_parts)
                + " " * (term.width - (render_width + len(h_pad)))
            )

        lines_used = v_pad_newlines + len(rows) + (1 if title is not None else 0)
        blank_rows = term.height - lines_used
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
