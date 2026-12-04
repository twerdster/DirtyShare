# DirtyShare 🕺

Simple connections for research code, with a command line and local browser console.

Send measurements between an acquisition program and an analysis script, pass results between languages, or inspect a peer without writing another test client. DirtyShare serves small experiments with two known peers on one computer or a trusted lab network. You choose the payload format; it carries complete byte messages.

DirtyShare's default Python backend uses only the standard library. The Python API, CLI and web console work without compiling a native library or setting library-path environment variables. The DS01 protocol also connects to the project's C, C++ and Rust implementations.

For cooperating programs under the same user on macOS/Linux, `SharedBuffer` provides named shared bytes with offset reads and writes. Python, C, C++ and Rust share one documented format. This is persistent shared state rather than a message queue.

## Development installation

This development build has not been published to PyPI. From the project checkout:

```sh
python -m pip install .
```

Once a release is published, the intended install command is `python -m pip install dirtyshare`.

## Command line

Start a listener:

```sh
dirtyshare recv tcp://127.0.0.1:9000 --timeout-ms -1
```

Send from another terminal:

```sh
dirtyshare send tcp://127.0.0.1:9000 "hello"
```

Use `dirtyshare --help` for file, binary, hex and base64 options.

## Local browser console

```sh
dirtyshare web
```

The console opens on loopback and provides channel controls, text/binary payloads, received-message downloads, an activity view and a real TCP loopback demo. It uses a local Python HTTP bridge; the browser does not open raw TCP connections itself.

## Python

```python
import dirtyshare

with dirtyshare.connect("tcp://127.0.0.1:9000") as channel:
    channel.send(b"hello")
```

The `dshare` Python import remains available for compatibility. The optional native C backend is exposed through `NativeChannel`, `native_connect` and `native_listen`; it needs a separately built native library.

## Named shared buffer

```python
from dirtyshare import SharedBuffer, unlink_shared

with SharedBuffer.create("experiment_demo", size=1024) as buffer:
    buffer.write(b"hello", offset=16)

# A separate same-user process can open this name.
with SharedBuffer.open("experiment_demo") as buffer:
    destination = bytearray(5)
    buffer.read_into(destination, offset=16)
    print(destination)

unlink_shared("experiment_demo")  # owner cleanup after peers finish
```

Closing only detaches; the object remains until explicit unlink. Creation rejects an existing name. Each read/write copies bytes under a cross-process lock; `read_into` reuses a destination buffer. There is no queue, change notification or multi-call transaction. A process dying mid-write can leave partial contents. The default five-second timeout bounds lock contention, not allocation, copying, OS setup or waiting for Python's handle lock. Names use 1–63 ASCII letters, digits, underscores or hyphens; capacity is fixed.

The default implementation needs no native binary. `NativeSharedBuffer` explicitly selects the separately built C library. See the [shared-memory guide](https://github.com/twerdster/DirtyShare/blob/main/docs/shared-memory.md) for ownership and native examples. The CLI and web console remain TCP tools.

## Scope

Early alpha with numeric IPv4 TCP endpoints, one peer per channel, bounded messages and explicit timeouts. TCP payloads are plaintext and unauthenticated. The web bridge binds only to loopback. Named shared buffers target same-user desktop macOS/Linux processes. Existing TCP checks have macOS and hosted Ubuntu evidence; shared-buffer checks passed on local macOS and hosted Ubuntu; the new hosted macOS job is queued. The MATLAB shared-buffer reader is unbuilt source only. ESP32 and mobile adapters remain planned.

The focus is a small, inspectable connection with minimal setup. There is no broker, schema generator, discovery, durable queue or automatic replay. Applications own payload metadata, acknowledgements, reconnection policy and experiment logging. DirtyShare does not provide hard real-time or safety-critical control.

See the [research scope](https://github.com/twerdster/DirtyShare/blob/main/docs/research.md) and [simulated measurement walkthrough](https://github.com/twerdster/DirtyShare/blob/main/docs/lab-stream.md).

MIT licensed.
