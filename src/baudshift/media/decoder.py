import queue
import threading

import av


def start_demux_worker(
    container: av.InputContainer,
    video_queue: queue.Queue,
    audio_queue: queue.Queue,
    pause_event: threading.Event,
    no_audio: bool,
    stop_event: threading.Event,
):
    def demux_worker():
        def put(q, item):
            while not stop_event.is_set():
                try:
                    q.put(item, timeout=0.1)
                    return True
                except queue.Full:
                    continue
            return False

        try:
            for packet in container.demux():
                if stop_event.is_set():
                    break

                pause_event.wait()

                if stop_event.is_set():
                    break

                if packet.stream.type == "video":
                    if not put(video_queue, packet):
                        break
                elif packet.stream.type == "audio" and not no_audio:
                    if not put(audio_queue, packet):
                        break
        finally:
            put(video_queue, None)
            put(audio_queue, None)

    demux_thread = threading.Thread(target=demux_worker, daemon=True)
    demux_thread.start()

    return demux_thread
