# Audio-device failure hangs startup

**Status:** diagnosed, fix planned, implementation deferred.

## Symptom

If the audio device cannot be opened (no device, busy device, broken
PortAudio/ALSA backend), `baudshift` hangs on startup instead of playing
the video without audio.

## Root cause

Two failure points combine into an infinite wait.

### 1. `state["audio_start_time"]` is only set on success

In `src/baudshift/audio/output.py`, `play_audio()` sets it *inside* the
successful open:

```python
with sd.OutputStream(...) as stream:
    state["audio_start_time"] = time.time()
    state["stream"] = stream
    ...
```

If `sd.OutputStream(...)` (or the preceeding `setup_audio_stream()` device
query) raises `sd.PortAudioError`, the `except` swallows it and the thread
dies. `state["audio_start_time"]` stays `None`.

### 2. `cli.py` waits forever

```python
while state["audio_start_time"] is None:
    time.sleep(0.05)
```

There is no liveness check and no timeout, so once the audio thread is
dead the main thread spins here forever.

### Cascade: an unread bounded audio queue blocks video

The demux worker is started **before** the audio thread, with
`no_audio = args.no_audio` captured at that moment. If audio is disabled
after the fact, the demuxer keeps producing audio packets into the bounded
`audio_queue(100)` with no consumer, eventually blocks in
`audio_queue.put()`, and video freezes too. So the audio decision must be
made before the demux worker starts.

## Fix plan

### `src/baudshift/audio/output.py`

Move the device query inside the thread so every audio failure lands in
one place, and signal readiness/error through `state`:

```python
def play_audio():
    try:
        device_sample_rate = setup_audio_stream()
        resampler = AudioResampler(
            format="flt", layout="mono", rate=int(device_sample_rate)
        )
        with sd.OutputStream(
            samplerate=device_sample_rate, channels=1, dtype="float32"
        ) as stream:
            state["audio_start_time"] = time.time()
            state["stream"] = stream
            ...existing playback loop...
    except sd.PortAudioError as e:
        state["audio_error"] = str(e)
    finally:
        state["audio_started"].set()
```

Drop the `device_sample_rate` parameter from `start_audio_player`.

### `src/baudshift/cli.py`

Decide audio availability **before** starting the demux worker:

```python
state = {
    "audio_start_time": None,
    "stream": None,
    "audio_started": threading.Event(),
    "audio_error": None,
}

audio_enabled = not args.no_audio
audio_thread = None
if audio_enabled:
    audio_thread, state = start_audio_player(
        audio_queue, pause_event, state, stop_event
    )
    if not state["audio_started"].wait(timeout=5.0):
        print("warning: audio device did not start; continuing without audio",
              file=sys.stderr)
        audio_enabled = False
    elif state["audio_error"] is not None:
        print(f"warning: audio unavailable ({state['audio_error']}); "
              "continuing without audio", file=sys.stderr)
        audio_enabled = False

demux_thread = start_demux_worker(
    container, video_queue, audio_queue, demux_pause_event,
    not audio_enabled, stop_event,
)

if not audio_enabled:
    state["audio_start_time"] = time.time()
audio_start_time = state["audio_start_time"]
```

Also:

- Import just `start_audio_player` (plus `sys` for the warning).
- Replace the remaining `args.no_audio` checks with `audio_enabled`
  (mainly the `finally` block).
- In `finally`, clean up audio when `audio_thread is not None` (not
  `audio_enabled`), so a late-opening stream is still aborted.
- Remove the now-redundant inner `while audio_start_time is None:` loop,
  which would otherwise be another potential hang.

**Why reorder instead of a shared flag:** fixing the producer/consumer
set before the demuxer starts avoids flag races and an orphaned queue to
drain.

## Verification

1. Temporarily add `raise sd.PortAudioError("test")` at the top of
   `play_audio`. Run any video: it should print the warning, play video
   with wall-clock pacing, and quit normally. Remove the line afterward.
2. Normal run with a working device: audio still plays, no change.
3. `--no-audio`: still works.
4. `q` / `Ctrl+C` still exit cleanly (no exit code `139`).

## Commit message

```
fix: don't hang when the audio device fails to open

Signal audio readiness/error from the player thread, wait with a
timeout, and fall back to wall-clock playback when the device is
unavailable. Start the demuxer only after the audio decision so a
failed device can't leave an undrained audio queue blocking video.
```
