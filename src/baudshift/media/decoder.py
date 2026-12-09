import queue
import threading

import av


def start_demux_worker(
    container: av.InputContainer, video_queue: queue.Queue, audio_queue: queue.Queue
):
    def demux_worker():
        try:
            for packet in container.demux():
                if packet.stream.type == "video":
                    video_queue.put(packet)
                elif packet.stream.type == "audio":
                    audio_queue.put(packet)
        finally:
            video_queue.put(None)
            audio_queue.put(None)

    demux_thread = threading.Thread(target=demux_worker)
    demux_thread.start()

    return demux_thread
