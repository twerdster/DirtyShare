# Python package

Build or install from the repository root, which contains the canonical `pyproject.toml`:

```sh
python -m pip install .
dirtyshare --help
dirtyshare web
```

The Python package, CLI, and local web console use the standard-library TCP backend by default. `SharedBuffer` additionally provides named, offset-addressed shared bytes for same-user macOS/Linux processes, using OS facilities through the standard library. A native C build is optional. `import dirtyshare` is the public product namespace; `import dshare` remains compatible with the original examples.

```python
from dirtyshare import SharedBuffer, unlink_shared

with SharedBuffer.create("experiment_demo", size=1024) as buffer:
    buffer.write(b"hello", offset=16)
with SharedBuffer.open("experiment_demo") as buffer:
    print(buffer.read(5, offset=16))
unlink_shared("experiment_demo")
```

Reads and writes copy bytes under a cross-process lock. Closing detaches; the owner explicitly unlinks after peers finish. This is current shared state, with no message queue or notification. A process dying during a write can leave partial contents. The default five-second timeout bounds lock contention rather than total call duration. See the [shared-memory guide](../../docs/shared-memory.md) for `read_into`, ownership and interoperability.

For the optional native backend, build the C library using CMake and use `dirtyshare.NativeChannel`, `dirtyshare.native_connect`, `dirtyshare.native_listen` or `dirtyshare.NativeSharedBuffer`. An explicit alternate library path can be selected with `DSHARE_LIBRARY`. It does not affect default Python APIs. The CLI and web console remain TCP tools.
