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
    # Demuxing runs off the main thread so file I/O never blocks rendering.
    # It forwards encoded packets into two bounded queues, one per consumer.
    def demux_worker():
        # Retry until the queue has room or shutdown is requested: this is
        # the backpressure that keeps memory bounded if a consumer lags.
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

                # Hold the worker here while demuxing is paused (for example
                # until playback is ready to start).
                pause_event.wait()

                if stop_event.is_set():
                    break

                # Video always feeds the rendering loop; audio is dropped
                # entirely when playback runs with --no-audio.
                if packet.stream.type == "video":
                    if not put(video_queue, packet):
                        break
                elif packet.stream.type == "audio" and not no_audio:
                    if not put(audio_queue, packet):
                        break
        finally:
            # Tell both consumers that no more packets are coming. Both
            # sentinels are sent even in no-audio mode.
            put(video_queue, None)
            put(audio_queue, None)

    # Daemon so shutdown does not depend on a thread blocked in put().
    demux_thread = threading.Thread(target=demux_worker, daemon=True)
    demux_thread.start()

    return demux_thread
