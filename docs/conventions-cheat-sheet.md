# Conventions Cheat Sheet

## 1. Percentiles (P50, P95, P99...)

The **P** stands for *Percentile*.

A percentile tells you the value below which a given percentage of measurements fall.

| Metric | Meaning |
|---|---|
| P50 | 50% of measurements are at or below this value |
| P62 | 62% are at or below this value |
| P90 | 90% are at or below this value |
| P95 | 95% are at or below this value |
| P99 | 99% are at or below this value |
| P100 | The maximum measured value |

**For Example:**

`P95 = 8 ms`

95% of operations completed in 8 milliseconds or less. The remaining 5% took longer.

### Why do we care?

An average can hide slow operations.

Imagine 100 requests:

- Most take 5 ms.
- A few take 500 ms.

The average might look acceptable, while some users experience terrible delays.

P95 and P99 expose those slow operations.

## 2. Conventions

Performance reports use a few common naming and notation conventions.

### Percentile notation

- `P` means percentile.
- The number after `P` represents the percentage.
- `P95` means the 95th percentile, not 95 milliseconds.
- `P50` is equivalent to the median.

### Units and abbreviations

| Notation | Meaning |
|---|---|
| `ms` | Milliseconds |
| `μs` | Microseconds |
| `ns` | Nanoseconds |
| `s` | Seconds |
| `fps` | Frames per second |
| `ops/s` | Operations per second |
| `MB/s` | Megabytes per second |
| `%` | Percentage |
| `avg` | Average |
| `min` | Minimum |
| `max` | Maximum |
| `stddev` | Standard deviation |

### Reading benchmark notation

| Notation | Interpretation |
|---|---|
| `P95 = 8 ms` | 95% of measurements are at or below 8 ms |
| `mean = 5 ms` | Average measurement is 5 ms |
| `4.2 ms → 3.1 ms` | Measurement decreased |
| `120 FPS` | 120 frames processed per second |
| `+15%` | Increased by 15% |
| `-15%` | Decreased by 15% |
| `≤ 10 ms` | Less than or equal to 10 ms |
| `≥ 10 ms` | Greater than or equal to 10 ms |

**Important:** Always check the unit. `500 μs` is half a millisecond, while `500 ms` is half a second. Those are very different performance results.

## 3. Common Statistical Metrics

| Term | Meaning |
|---|---|
| Mean | Arithmetic average |
| Median | Middle value after sorting measurements; same as P50 |
| Min | Smallest measured value |
| Max | Largest measured value |
| Range | Max minus Min |
| Std Dev | Standard deviation; measures how spread out values are |
| Variance | Square of standard deviation |
| P95 - P50 | Difference between typical and slower measurements |

## 4. Performance Measurements

| Term | Meaning | Unit |
|---|---|---|
| Latency | Time taken for one operation | ms, μs, s |
| Throughput | Amount of work completed per unit of time | ops/s, requests/s |
| FPS | Frames processed or displayed per second | frames/s |
| Bandwidth | Amount of data transferred per second | MB/s, GB/s |
| CPU Usage | Percentage of CPU capacity being used | % |
| Memory Usage | Amount of RAM consumed | MB, GB |
| IOPS | Input/output operations per second | IOPS |

## 5. Time Units

| Unit | Equivalent |
|---|---:|
| 1 second (s) | 1,000 milliseconds |
| 1 millisecond (ms) | 1,000 microseconds |
| 1 microsecond (μs) | 1,000 nanoseconds |
| 1 nanosecond (ns) | 0.001 microseconds |

For example:

`0.502 ms = 502 μs = 0.000502 s`

## 6. How to Read a Benchmark

Given:

`mean 0.502 ms · p95 0.598 ms`

Interpretation:

- Mean: Average execution time was 0.502 ms.
- P95: 95% of executions took 0.598 ms or less.
- Difference: The P95 is 0.096 ms above the average.

A low difference between P50 and P95 often indicates consistent performance, though the full distribution matters.

## 7. Quick Rules of Thumb

- **Lower latency is better.**
- **Higher throughput is better**, provided the results are comparable.
- **Lower P95/P99 is better** for responsiveness.
- **Averages alone are insufficient** for understanding performance.
- **Always compare the same workload, hardware, and measurement conditions.**
- **Never compare numbers without checking their units.**

### The one thing to remember

`P95 = 10 ms`

Means **95 out of every 100 measured operations took 10 ms or less**, assuming the measurements represent the workload you're analyzing.

That's it. P95 isn't a mysterious performance formula. It's just a percentile.

## 8. Commit Message Conventions

Use a consistent prefix to make the purpose of each commit clear.

| Prefix | Purpose |
|---|---|
| `feat:` | New functionality |
| `fix:` | Bug fixes |
| `perf:` | Performance improvements |
| `test:` | Tests |
| `docs:` | Documentation |
| `refactor:` | Internal restructuring |
| `chore:` | Maintenance |

Keep the subject short and specific. Use the body to explain what changed and why when the subject is not enough.
