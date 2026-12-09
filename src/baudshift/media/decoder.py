import queue
import threading
from pathlib import Path

import av


def start_demux_worker(
    video_path: Path, video_queue: queue.Queue, audio_queue: queue.Queue
):
    def demux_worker():
        container = av.open(video_path)
        try:
            for packet in container.demux():
                if packet.stream.type == "video":
                    video_queue.put(packet)
                elif packet.stream.type == "audio":
                    audio_queue.put(packet)
        finally:
            video_queue.put(None)
            audio_queue.put(None)
            container.close()

    demux_thread = threading.Thread(target=demux_worker)
    demux_thread.start()

    return demux_thread
