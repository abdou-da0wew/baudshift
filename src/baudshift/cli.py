import av
import numpy as np
from av.video.reformatter import VideoReformatter

container = av.open("video/Bad apple.webm")
v_stream = container.streams.video[0]

if container.streams.audio is not None:
    a_stream = container.streams.audio[0]
else:
    a_stream = None

print("Video width: ", v_stream.width)
print("Video height: ", v_stream.height)
print("FPS: ", v_stream.average_rate)
print("Time base: ", v_stream.time_base)

print("Audio sample rate: ", a_stream.sample_rate)
print("Audio layout: ", a_stream.layout.name)

reformatter = VideoReformatter()
ramp = " .:-=+*#%@"
lookup = np.array([ramp[i * len(ramp) // 256] for i in range(256)])

for v_frame in container.decode(video=0):
    print(f"Frame res: {v_frame.width}x{v_frame.height}")
    print("Frame pts: ", v_frame.pts)

    scaled_frame = reformatter.reformat(v_frame, width=80, height=45, format="gray")
    luma_grid = scaled_frame.to_ndarray(format="gray")
    print(luma_grid.shape)

    ascii_grid = "\n".join(["".join(row) for row in lookup[luma_grid]])
    print(ascii_grid)

    break
