# A small measurement stream

Try the research workflow with two Python processes: one produces simulated voltage measurements, and the other validates and prints them. It uses the existing byte-message API, JSON from Python's standard library, and one persistent connection. No sensor, account, native build, or extra dependency is required.

This desktop example runs on the Python backend. macOS has local verification and Linux has passed hosted CI. MATLAB, ESP32, and mobile adapters remain planned; this example does not establish support on those targets.

## Run it

From the repository root, install the package in your Python environment:

```sh
python3 -m pip install .
```

In terminal one, start the receiver:

```sh
python3 examples/python/lab_stream.py receive
```

It announces that it is opening a listener and waits for one peer. That announcement is not a readiness guarantee: binding and accepting occur inside `dirtyshare.listen`. After starting it, run the sender in terminal two:

```sh
python3 examples/python/lab_stream.py send
```

The receiver prints five JSON records, with sequence numbers 0–4, relative simulation times 0.00–0.04 seconds, and voltage values. The sender finishes with:

```text
Receiver acknowledged 5 samples.
```

Use `--count 20` on **both** commands to change the expected count (1–10,000). Use `--endpoint tcp://127.0.0.1:9002` on both commands to choose another port. To connect two permitted machines, the receiver can listen on `tcp://0.0.0.0:9001`; the sender must use the receiver's actual LAN IPv4 address. DS01 is plaintext and unauthenticated: use known peers on a trusted network or an appropriate secure channel. The default loopback example stays on your machine.

## What the example agrees on

Each sample is one UTF-8 JSON message:

```json
{"type":"sample","seq":0,"t_s":0.0,"value":1.5,"unit":"V"}
```

`seq` starts at zero; `t_s` is nonnegative relative simulation time in seconds, `value` is a finite number, and `unit` is `V`. The receiver checks the sequence, numeric fields, units, and ordered timestamps. Values and timestamps are simulated deterministically; messages are sent as fast as the connection permits. This is not a sampling-rate or network-timing guarantee.

After the last sample, the sender transmits `{"type":"end","count":5}` and waits for `{"type":"ack","count":5}`. The receiver sends this acknowledgement only after validating all records and completing their stdout writes. It does not promise durable storage or later analysis. A broken stdout pipe therefore fails the receiver instead of reporting completion.

These message types are this example's application convention, not additional DirtyShare protocol features. DirtyShare carries the bytes; both peers agree on their meaning. The explicit acknowledgement shows how to distinguish a successful `send` from application completion.

## Adapt it to an experiment

Replace the simulated values with measurements from your acquisition code, keeping the unit and timestamp definition explicit. Replace the receiver's `print` with the processing step that must complete before acknowledgement. Keep raw-data logging and experiment metadata in your own acquisition or analysis tools.

Messages are capped at 4 KiB in this example, and each send/receive has a five-second I/O deadline. Only the receiver's initial wait for a connection is indefinite. A disconnect, invalid record, wrong count, or unexpected acknowledgement produces a nonzero exit. Neither the example nor the library reconnects or replays experiment commands automatically: decide whether a new connection is safe before restarting.

For an initial connectivity check without sample validation, use the [CLI](cli.md) or [local console](web.md). For raw numeric arrays, agree on dtype, shape, byte order, memory order, and units before sending; JSON here is only a readable starting point. The [research scope](research.md), [protocol](protocol.md), and [architecture](architecture.md) describe the wider boundaries.
