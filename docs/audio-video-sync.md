# Audio/video sync at large color terminals

**Status:** diagnosed, fix proposed, implementation deferred.

## Symptom

When running with `-c` (color), shrinking the terminal font (making the
terminal much larger) causes the audio to lag progressively behind the
video. The video appears to "race ahead". Grayscale playback is unaffected.

Example: starting at `121x45`, then resizing/shrinking the font to
`405x132` mid-playback, audio drifts out of sync within a few seconds.

## What was ruled out

### 1. Bounded queues / head-of-line blocking

Theory: the single demux thread feeds two bounded queues; a slow video
consumer fills `video_queue(100)`, the demux thread blocks in
`video_queue.put()`, and can no longer demux audio, starving `audio_queue`.

Measurement from `audio/output.py` instrumentation immediately disproved
this:

```
elapsed=16.07s written=16.11s lag= -36.9ms empty_gets=0 qsize=100
elapsed=20.08s written=20.12s lag= -36.9ms empty_gets=0 qsize=100
```

- `qsize=100` — the audio queue was **full** the whole time.
- `empty_gets=0` — the audio thread never had to wait for a packet.

So audio was never starved of data by the demuxer. The two-container
refactor that was proposed for this theory is **not needed**.

### 2. GIL starvation from `np.unique(..., axis=0)`

The color renderer used:

```python
unique_colors, inverse = np.unique(flat_grid, axis=0, return_inverse=True)
```

This call does **not release the GIL** for its entire duration:

| render size | `np.unique(axis=0)` | max GIL stall |
| ----------- | ------------------- | ------------- |
| 320x100     | 27.8 ms             | 27.8 ms       |
| 500x160     | 78.9 ms             | 81.2 ms       |

Packing each RGB triple into a single `uint32` and using the 1-D
`np.unique()` is ~15x faster and releases the GIL:

| render size | `np.unique(packed 1-D)` | max GIL stall |
| ----------- | ----------------------- | ------------- |
| 320x100     | 1.9 ms                  | 1.2 ms        |
| 500x160     | 5.7 ms                  | 1.8 ms        |

This fix is already applied in `src/baudshift/video/renderer.py` and is
worth keeping. However, **the lag persisted after it**, so GIL stalls are
not the root cause.

## Actual root cause

At very large sizes, a single truecolor frame is tens of MB of ANSI data.
Rendering it and pushing it through the terminal saturates the machine for
that stretch. The audio device buffer underruns: it plays silence, and once
the device loses time it can never play faster to catch up. The audio is
then permanently late.

Evidence from `/tmp/audio.log` when the terminal grew to `405x132`:

```
elapsed=48.20s written=48.19s lag=  +4.8ms
elapsed=49.24s written=49.02s lag=+218.5ms
...
elapsed=63.65s written=60.44s lag=+3216.9ms
elapsed=64.66s written=61.44s lag=+3216.8ms   <- stabilizes
```

Over ~15 s the audio thread wrote ~3.2 s less than realtime, then resumed
writing exactly at realtime, leaving audio permanently 3.2 s behind.

Meanwhile video is paced by the **wall clock**:

```python
elapsed_audio = time.time() - audio_start_time - time_paused
```

so video stays on schedule and is now ~3.2 s ahead of what is actually
heard. That is the "video races audio" effect, and the "sudden pause" was
the main thread choking on a single gigantic frame.

## Proposed solution

### 1. Drive video pacing from the audio clock (primary fix)

Have the audio thread publish how many seconds of audio it has actually
handed to the device, and pace video against that instead of wall time.
When audio underruns, video slows with it and the two stay in sync; video
can never race ahead.

In `src/baudshift/audio/output.py`, inside `play_audio()`:

```python
state["audio_start_time"] = time.time()
state["stream"] = stream
state["audio_pos"] = 0.0
written = 0
...
for a_frame in packet.decode():
    for r_frame in resampler.resample(a_frame):
        arr = r_frame.to_ndarray().T
        stream.write(arr)
        written += arr.shape[0]
        state["audio_pos"] = written / device_sample_rate
```

In `src/baudshift/cli.py`:

```python
state = {"audio_start_time": None, "stream": None, "audio_pos": None}
```

Add a clock helper near the pacing code:

```python
def audio_sec():
    pos = state.get("audio_pos")
    if pos is not None and audio_thread is not None and audio_thread.is_alive():
        return pos
    return time.time() - audio_start_time - time_paused
```

Use it in the pacing block:

```python
target_sec = float(v_frame.pts * v_stream.time_base)

if target_sec < audio_sec() - (1 / fps):
    continue
while True:
    diff = target_sec - audio_sec()
    if diff <= 0:
        break
    time.sleep(min(diff, 0.02))
```

Because `audio_pos` freezes while audio is paused (the thread stops
writing), pause handling keeps working without extra bookkeeping.

Falls back to wall clock for `--no-audio`, or if the audio thread has
ended or failed to start.

### 2. Larger output buffer

Open the output stream with `latency="high"` to absorb short render
hitches instead of immediately underrunning. This helps but is not
sufficient alone at extreme sizes.

### 3. Reduce output volume (the real performance fix)

Even with correct pacing, audio will still underrun at `405x132` unless we
produce less data and spend less time on the main thread. In rough order
of impact:

1. **Differential redraw** — only rewrite rows/cells that changed since
   the last frame instead of re-emitting the whole screen. Biggest win.
2. **Shorter color codes** — 256-color (`\x1b[38;5;Nm`) instead of 24-bit
   truecolor, ~3x less data per run.
3. **Color quantization** — merge adjacent near-identical runs into a
   single escape sequence.
4. **Cap default dimensions** so absurd sizes require explicit `-w`/`-i`.

## Related, already-fixed issue

`np.unique(..., axis=0)` GIL stalls (see above) are fixed by RGB packing
in `src/baudshift/video/renderer.py`. Keep that change even though it did
not fix the lag on its own.
