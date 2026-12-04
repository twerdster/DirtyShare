# DirtyShare 🕺

Small byte messages across languages, with a command line and local browser console.

DirtyShare's default Python backend uses only the standard library. The Python API, CLI and web console work without compiling a native library or setting library-path environment variables. The DS01 protocol also connects to the project's C, C++ and Rust implementations.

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

## Scope

Early alpha with numeric IPv4 TCP endpoints, one peer per channel, bounded messages and explicit timeouts. TCP payloads are plaintext and unauthenticated. The web bridge binds only to loopback. Mobile/embedded packaging, MATLAB and shared-memory transport remain planned. Source and wheel behavior have been tested locally on macOS; other platforms need validation.

MIT licensed.
