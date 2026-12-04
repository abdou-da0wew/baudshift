import av
import numpy as np
from av.video.reformatter import VideoReformatter
from blessed import Terminal

MIN_COLS = 24
MIN_ROWS = 10

container = av.open("video/Bad apple.webm")
v_stream = container.streams.video[0]

if container.streams.audio is not None:
    a_stream = container.streams.audio[0]
else:
    a_stream = None

fps = float(v_stream.average_rate)
reformatter = VideoReformatter()
ramp = " .'^\",:;Il!i><~+_-?][}{1)(|\\/tfjrxnuvczXYUJCLQ0OZmwqpdbkhao*#MW&8%B@$"
lookup = np.array([ramp[i * len(ramp) // 256] for i in range(256)])
term = Terminal()

effective_aspect = (v_stream.height / v_stream.width) * 0.5
render_width = int(min(term.width, term.height / effective_aspect))
render_height = int(render_width * effective_aspect)

try:
    with term.fullscreen(), term.hidden_cursor(), term.cbreak():
        for v_frame in container.decode(video=0):
            scaled_frame = reformatter.reformat(
                v_frame, width=render_width, height=render_height, format="gray"
            )
            luma_grid = scaled_frame.to_ndarray(format="gray")

            ascii_grid = "\n".join(["".join(row) for row in lookup[luma_grid]])
            if term.width < MIN_COLS or term.height < MIN_ROWS:
                msg = f"Terminal size is too small. Minimum size is {MIN_COLS}x{MIN_ROWS}."
                print(
                    f"{'\n' * (term.height // 2) + ' ' * ((term.width - len(msg)) // 2)}{msg}",
                    flush=True,
                )
                break
            print(term.move_xy(0, 0) + ascii_grid, end="", flush=True)
            key = term.inkey(timeout=1 / fps)
            if key in ("q", "Q", "\x1b"):
                break
            if key == " ":
                term.inkey()

except KeyboardInterrupt:
    pass
