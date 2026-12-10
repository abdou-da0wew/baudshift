import av
import numpy as np
from av.video.reformatter import VideoReformatter
from blessed import Terminal


def calculate_render_dimensions(
    term: Terminal,
    v_stream: av.VideoStream,
    args_width: int | None,
    args_height: int | None,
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
    color: bool = False,
) -> str:
    ascii_grid = ""
    if not color:
        scaled_frame = reformatter.reformat(
            v_frame, width=render_width, height=render_height, format="gray"
        )
        luma_grid = scaled_frame.to_ndarray(format="gray")

        h_pad = " " * ((term.width - render_width) // 2)
        v_pad = "\n" * ((term.height - render_height) // 2)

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
        v_pad = "\n" * ((term.height - render_height) // 2)

        rows = []
        flat_grid = rgb_grid.reshape(-1, 3)
        unique_colors, inverse = np.unique(flat_grid, axis=0, return_inverse=True)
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

        ascii_grid = v_pad + "\n".join(rows)

    return ascii_grid
