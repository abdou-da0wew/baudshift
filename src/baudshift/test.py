# Ad-hoc developer probe, not part of the pytest suite in tests/.
# Opens a hardcoded sample file and prints one pixel from the fourth frame
# to inspect what PyAV's rgb24 conversion produces.
import av
from av.video.reformatter import VideoReformatter

container = av.open("video/Bad apple.webm")
reformatter = VideoReformatter()

for n, frame in enumerate(container.decode(video=0)):
    # n == 3 is the fourth decoded frame (zero-based index).
    if n == 3:
        print(reformatter.reformat(frame, format="rgb24").to_ndarray()[0][0])
        break
