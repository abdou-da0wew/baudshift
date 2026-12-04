import av
import numpy as np
from av.video.reformatter import VideoReformatter
from blessed import Terminal

container = av.open("video/Bad apple.webm")
v_stream = container.streams.video[0]

if container.streams.audio is not None:
    a_stream = container.streams.audio[0]
else:
    a_stream = None


reformatter = VideoReformatter()
ramp = " .:-=+*#%@"
lookup = np.array([ramp[i * len(ramp) // 256] for i in range(256)])
term = Terminal()

for v_frame in container.decode(video=0):
    scaled_frame = reformatter.reformat(v_frame, width=80, height=45, format="gray")
    luma_grid = scaled_frame.to_ndarray(format="gray")

    ascii_grid = "\n".join(["".join(row) for row in lookup[luma_grid]])
    with term.fullscreen(), term.hidden_cursor():
        print(term.move_xy(0, 0) + ascii_grid, end="", flush=True)

    break
