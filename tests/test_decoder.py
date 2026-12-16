import queue
import threading

from baudshift.media.decoder import start_demux_worker


class FakeStream:
    def __init__(self, stream_type):
        self.type = stream_type


class FakePacket:
    def __init__(self, stream_type, label):
        self.stream = FakeStream(stream_type)
        self.label = label


class FakeContainer:
    def __init__(self, packets):
        self.packets = packets

    def demux(self):
        yield from self.packets


def collect_until_sentinel(target_queue):
    items = []
    while True:
        item = target_queue.get(timeout=1)
        if item is None:
            return items
        items.append(item)


def test_demux_routes_video_and_audio_and_ignores_other_streams():
    video_packets = [
        FakePacket("video", "v1"),
        FakePacket("video", "v2"),
    ]
    audio_packets = [FakePacket("audio", "a1")]
    container = FakeContainer(
        [
            video_packets[0],
            audio_packets[0],
            FakePacket("subtitle", "s1"),
            video_packets[1],
        ]
    )
    video_queue = queue.Queue(maxsize=8)
    audio_queue = queue.Queue(maxsize=8)
    pause_event = threading.Event()
    pause_event.set()
    stop_event = threading.Event()

    worker = start_demux_worker(
        container,
        video_queue,
        audio_queue,
        pause_event,
        no_audio=False,
        stop_event=stop_event,
    )
    worker.join(timeout=2)

    assert not worker.is_alive()
    assert collect_until_sentinel(video_queue) == video_packets
    assert collect_until_sentinel(audio_queue) == audio_packets


def test_demux_skips_audio_when_disabled():
    video_packet = FakePacket("video", "v1")
    audio_packet = FakePacket("audio", "a1")
    video_queue = queue.Queue(maxsize=8)
    audio_queue = queue.Queue(maxsize=8)
    pause_event = threading.Event()
    pause_event.set()
    stop_event = threading.Event()

    worker = start_demux_worker(
        FakeContainer([video_packet, audio_packet]),
        video_queue,
        audio_queue,
        pause_event,
        no_audio=True,
        stop_event=stop_event,
    )
    worker.join(timeout=2)

    assert not worker.is_alive()
    assert collect_until_sentinel(video_queue) == [video_packet]
    assert collect_until_sentinel(audio_queue) == []


def test_demux_worker_can_stop_when_video_queue_is_full():
    packets = [FakePacket("video", "v1"), FakePacket("video", "v2")]
    video_queue = queue.Queue(maxsize=1)
    audio_queue = queue.Queue(maxsize=1)
    pause_event = threading.Event()
    pause_event.set()
    stop_event = threading.Event()

    worker = start_demux_worker(
        FakeContainer(packets),
        video_queue,
        audio_queue,
        pause_event,
        no_audio=True,
        stop_event=stop_event,
    )

    assert video_queue.get(timeout=1) is packets[0]
    # The producer can finish only after the stop signal releases its retry loop.
    stop_event.set()
    worker.join(timeout=2)

    assert not worker.is_alive()
