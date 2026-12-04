# Named shared bytes

Use `SharedBuffer` when cooperating programs on one macOS or Linux computer need a named byte buffer that outlives an individual handle. One program creates it; Python, C, C++ or Rust programs under the same user ID can open it and copy ranges by byte offset. The implementation uses a persistent OS mapping and cross-process file locks. No native build is required for the default Python API.

Use a [TCP channel](four-operations.md) when each item should arrive as a message, or when the programs run on different computers. Shared-buffer reads are snapshots of current bytes: repeated reads may return the same value, and writes can replace data before a reader sees it. There is no queue or new-data notification.

## Python

Install from the repository root with `python3 -m pip install .`. This development version has not been published to PyPI.

Create and fill the buffer in one process:

```python
import struct
from dirtyshare import SharedBuffer

with SharedBuffer.create("experiment_demo", size=1024) as buffer:
    buffer.write(struct.pack("<f", 23.4), offset=16)
# The name remains available after this process exits.
```

Read it in another process running as the same user:

```python
import struct
from dirtyshare import SharedBuffer

with SharedBuffer.open("experiment_demo") as buffer:
    sample = bytearray(4)
    buffer.read_into(sample, offset=16)
    print(struct.unpack("<f", sample)[0])
```

After the peers finish, the owner cleans up explicitly:

```python
from dirtyshare import unlink_shared
unlink_shared("experiment_demo")
```

`read(size, offset=0)` returns new `bytes`; omitting `size` reads through the buffer end. `read_into(destination, offset=0)` copies exactly the destination's byte length into a writable, contiguous buffer and returns that length. `write(data, offset=0)` copies bytes into the buffer. None of these exposes a zero-copy view. Reuse a destination with `read_into()` when repeated allocation would be unnecessary.

Names contain 1–63 ASCII letters, digits, `_` or `-`. Capacity is positive and fixed at creation; the default is 1 MiB. New data starts zero-filled. Out-of-range reads and writes fail before copying; a zero-length operation at the buffer end is valid. There is no automatic resize or replacement of an existing object. Agree on payload layout, byte order, dtype, shape and version in the application; do not share raw language object layouts.

`SharedBufferError` subclasses `dirtyshare.Error` and retains its `.status`; lock contention can raise `DS_TIMEOUT`, and incompatible metadata raises `DS_PROTOCOL`. Invalid Python argument types or ranges may raise `TypeError` or `ValueError`.

## Ownership and synchronization

- `close()` and context-manager exit detach only this handle. Other handles and the name remain available. Closing is idempotent.
- The creator owns cleanup. `buffer.unlink()` is allowed after closing, and `unlink_shared(name)` works without a handle. Unlinking an already missing name succeeds.
- Existing mappings survive unlink. Creating the same name afterwards produces a different object, so finish with existing peers before unlinking or recreating it.
- Each read/write is locked across cooperating processes, including separate handles in one process. Multiple calls are not one transaction. Put a coherent snapshot in one write when possible.
- Process death releases the OS lock but can leave partially written bytes. Reinitialize or recreate the buffer before trusting data after such a failure. These objects are not durable experiment storage.
- Open a fresh handle in each child after `fork`; inherited handles cannot be used for I/O. Use one caller at a time per native C/C++/Rust handle. Python serializes operations and close on each handle.

Operations that acquire the cross-process lock accept `timeout_ms` in Python and C/C++; Rust provides timeout variants. The default is 5000: `-1` waits indefinitely, `0` makes one lock attempt, and a positive value bounds lock contention with a monotonic deadline. This is not a whole-call deadline: allocation, copying, OS setup and waiting for Python's per-handle thread lock are outside it. There is no wait-for-change operation.

Data objects are private to the current user with mode `0600`. Stable lock sidecars under `/tmp/dirtyshare-<uid>/` remain after unlink so live handles continue to share one lock domain. Only cooperating access through this contract is synchronized; same-user code can access OS objects directly. The implementation targets desktop macOS/Linux, not Windows, iOS, Android or ESP32 shared-memory APIs. Local macOS and [hosted Ubuntu interoperability checks](https://github.com/twerdster/DirtyShare/actions/runs/47399390372) passed. The new hosted macOS job is queued.

## Native examples

The optional native library uses the same bytes and locking contract as default Python. Build it with CMake from the repository root:

```sh
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build
```

Then mix languages against one named buffer:

```sh
build/dshare_shared create cross_language_demo 1024
python3 examples/python/shared_buffer.py write cross_language_demo hello 16
build/dshare_cpp_shared read cross_language_demo 5 16
build/dshare_shared unlink cross_language_demo
```

The C++ reader prints `68656c6c6f`. These example commands do not keep a writer running; the named object persists between invocations.

| Language | API | Runnable source |
| --- | --- | --- |
| C | [`dshare_shared.h`](../include/dshare_shared.h): open, size, write, read, close, unlink | [`shared_buffer.c`](../examples/c/shared_buffer.c) |
| C++ | [`dshare::SharedBuffer`](../include/dshare_shared.hpp) move-only owner | [`shared_buffer.cpp`](../examples/cpp/shared_buffer.cpp) |
| Rust | [`dshare::SharedBuffer`](../bindings/rust/src/shared.rs) owner and `unlink_shared` | [`shared_buffer.rs`](../examples/rust/shared_buffer.rs) |
| Python | `SharedBuffer`; optional `NativeSharedBuffer` over the C ABI | [`shared_buffer.py`](../examples/python/shared_buffer.py) |
| MATLAB | [`getShared(name, offset, size)`](../bindings/matlab) reader | MEX source only; not built or run in MATLAB |

Rust builds against the same library: set `DSHARE_LIB_DIR="$PWD/build"`, then run `cargo build --manifest-path bindings/rust/Cargo.toml --examples`. Its `shared_buffer` example accepts the same create/write/read/unlink arguments. See [native build and loading](architecture.md#build-and-load-the-existing-bindings) for library paths and CMake installation. Explicit Python `NativeSharedBuffer` needs that separately built library; `DSHARE_LIBRARY` selects it and does not affect default `SharedBuffer`.

The [format specification](shared-memory-format.md) defines names, the portable 128-byte header and OS details. This is a new format inspired by the original DirtyDataSharing operations; it does not attach to the old Boost/native-struct layout. The CLI and web console remain TCP tools.

See the [performance measurements](shared-memory-performance.md) for the measured workload, comparisons and their limits.
