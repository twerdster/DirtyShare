# Four operations, one measurement

Two Python programs exchange a temperature measurement and an acknowledgement over real loopback TCP. The sender explicitly **opens**, **sends**, **receives** and **closes** a channel. The receiver uses the same operations, receiving before sending.

The example uses Python's standard library and the existing DirtyShare API. No native build or extra dependency is required. The temperature is a fixed demonstration value, not a sensor reading.

## Run the example

For a fresh checkout on macOS or Linux:

```sh
git clone https://github.com/twerdster/DirtyShare.git
cd DirtyShare
python3 -m venv .venv
.venv/bin/python -m pip install .
```

In terminal one, from that checkout:

```sh
.venv/bin/python examples/python/four_operations.py receive
```

It announces that it is opening a listener, then waits for a peer. This announcement is not a bind-readiness signal; `OPEN` prints only after accepting a connection. Start the sender in terminal two, also from the checkout:

```sh
.venv/bin/python examples/python/four_operations.py send
```

The sender prints:

```text
OPEN     tcp://127.0.0.1:9003
SEND     {"temperature_C":23.4}
RECEIVE  ACK temperature_C=23.4
CLOSE    channel released
```

The receiver prints `OPEN`, `RECEIVE`, `SEND`, `CLOSE`. Use `--endpoint tcp://127.0.0.1:9004` on both commands if the default port is occupied.

## Sender: the four calls

This is the exchange from the runnable [example](../examples/python/four_operations.py), without its command-line and progress-output code:

```python
import dirtyshare

# 1. OPEN a channel to the receiver.
channel = dirtyshare.connect(
    "tcp://127.0.0.1:9003", max_message_bytes=4096, timeout_ms=5000
)
try:
    # 2. SEND one complete byte message.
    channel.send(b'{"temperature_C":23.4}', timeout_ms=5000)

    # 3. RECEIVE the receiver's acknowledgement.
    reply = channel.recv(timeout_ms=5000)
    if reply != b"ACK temperature_C=23.4":
        raise ValueError("unexpected acknowledgement")
    print(reply.decode())
finally:
    # 4. CLOSE, even if an operation failed.
    channel.close()
```

`connect` and `listen` are the two ways to open a Python channel. There is no separate Python `open()` function. The native C equivalents are `ds_open`, `ds_send`, `ds_recv` and `ds_close`.

## Receiver: a peer for the sender

Start this before the sender if you prefer to copy the code directly:

```python
import json
import dirtyshare

channel = dirtyshare.listen(
    "tcp://127.0.0.1:9003", max_message_bytes=4096, timeout_ms=-1
)
try:
    measurement = channel.recv(timeout_ms=5000)
    if json.loads(measurement) != {"temperature_C": 23.4}:
        raise ValueError("unexpected measurement")
    print(measurement.decode())
    channel.send(b"ACK temperature_C=23.4", timeout_ms=5000)
finally:
    channel.close()
```

The receiver waits indefinitely only for its initial connection. Subsequent I/O has a five-second deadline; each message is capped at 4 KiB. It accepts one peer, exchanges one measurement and acknowledgement, then exits. Failures produce a nonzero exit in the runnable script; neither peer reconnects or replays data automatically.

The acknowledgement means the receiver decoded and validated this example's measurement. A successful `send` alone does not prove that, and this acknowledgement does not promise durable storage. JSON and the acknowledgement text are conventions of the example, not additional DirtyShare operations. Keep experiment logging and other payload formats in your application.

The [website walkthrough](https://twerdster.github.io/DirtyShare/#demo) illustrates these steps in the browser. Run the Python pair above to exercise actual TCP. For repeated measurements, continue with the [lab stream example](lab-stream.md).
