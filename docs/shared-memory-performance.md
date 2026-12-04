# Shared-memory handoff measurements

On an Apple M3 Max running macOS 15.1.1 and Python 3.14.4, the new shared-buffer workflow completed an 8 MiB handoff plus acknowledgement in about **0.32 ms**, compared with **0.57 ms** for DirtyShare's default Python TCP workflow. Small messages were close. These exploratory results describe this machine and workload.

Median of three per-trial p50 measurements, in microseconds:

| Payload | Python SharedBuffer | NativeSharedBuffer | Python TCP Channel |
|---|---:|---:|---:|
| 64 bytes | 28.917 | 25.292 | 29.417 |
| 4 KiB | 29.458 | 25.500 | 30.209 |
| 1 MiB | 59.500 | 65.334 | 94.270 |
| 8 MiB | 318.125 | 312.480 | 567.459 |

At 8 MiB, median per-trial p99 values were 347.958, 345.250 and 600.125 µs respectively. Effective loop payload rates were about 24,960, 25,472 and 14,040 MiB/s. These are cache-hot workflow rates, **not raw memory or transport bandwidth**.

## What was measured

[The benchmark](../tools/benchmark_shared.py) spawns two Python processes with persistent connections/mappings and reused input/output buffers. Each trial runs 50 warmups and 200 timed handoffs. Three repeats for each method/size run in a seeded random order: all 36 trials completed. Setup, allocation and sequence-marker preparation are excluded. Sending/copying, receiver checks, notification and acknowledgement are included.

Shared buffers require a Pipe notification after writing; TCP frame arrival supplies its own notification. All methods acknowledge over a Pipe before the next transfer, preventing overwrite before the reader finishes. Every transfer checks sequence markers at both ends; the first/final transfers check the entire body. Both shared APIs copy bytes, and receivers use read_into/recv_into.

[Raw samples, environment and source hashes](benchmarks/shared-memory-2026-12-04.json) are retained. Reproduce after building the optional native library:

```sh
python3 tools/benchmark_shared.py --output build/shared-benchmark-new.json
```

After measurement, native metadata checks were tightened to reject special permission bits, matching Python. The timed read/write paths did not change; the retained hashes identify the measured sources.

## Limits

Other project build/correctness checks overlapped some trials; there was no CPU pinning or system-load isolation. TCP's 1 MiB per-trial p50 ranged from about 93 to 171 µs. Avoid ranking close small-message/1 MiB differences. The 8 MiB repeats were substantially more stable, supporting roughly 1.8× faster completed handoffs here.

P99 uses only 200 samples per trial, and the table reports medians of per-trial statistics rather than pooled percentiles. There are no confidence intervals. Raw CPU fields are approximate summed process core-equivalents with slightly different sender/receiver timing windows, not host utilization. The native binary/compiler identity is not captured.

This measures a single-buffer, uncontended, copied Python workflow. It establishes neither one-way latency, zero-copy, peak streaming bandwidth, contention behaviour nor cross-language performance. It does not compare competing libraries. Earlier DirtyDataSharing measurements concern different code and are not these results.
