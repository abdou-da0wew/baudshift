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
) -> str:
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

    return ascii_grid
