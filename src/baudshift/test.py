import av
from av.video.reformatter import VideoReformatter

container = av.open("video/Bad apple.webm")
reformatter = VideoReformatter()

for n, frame in enumerate(container.decode(video=0)):
    if n == 3:
        print(reformatter.reformat(frame, format="rgb24").to_ndarray()[0][0])
        break
