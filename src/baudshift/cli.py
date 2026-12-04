import av
import numpy as np
from av.video.reformatter import VideoReformatter
from blessed import Terminal

container = av.open("video/OIIA.webm")
v_stream = container.streams.video[0]

if container.streams.audio is not None:
    a_stream = container.streams.audio[0]
else:
    a_stream = None


reformatter = VideoReformatter()
ramp = " .:-=+*#%@"
lookup = np.array([ramp[i * len(ramp) // 256] for i in range(256)])
term = Terminal()

effective_aspect = (v_stream.height / v_stream.width) * 0.5
render_width = int(min(term.width, term.height / effective_aspect))
render_height = int(render_width * effective_aspect)

for v_frame in container.decode(video=0):
    scaled_frame = reformatter.reformat(
        v_frame, width=render_width, height=render_height, format="gray"
    )
    luma_grid = scaled_frame.to_ndarray(format="gray")

    ascii_grid = "\n".join(["".join(row) for row in lookup[luma_grid]])
    with term.fullscreen(), term.hidden_cursor():
        print(term.move_xy(0, 0) + ascii_grid, end="", flush=True)

    break
