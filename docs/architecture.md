# Architecture

DirtyShare is an experimental, original implementation for exchanging bytes in small research setups. TCP channels carry bounded messages between known peers. Named shared buffers expose persistent byte ranges to cooperating same-user programs on one macOS/Linux computer. Applications choose between messages and snapshots according to their workflow.

Python provides standard-library TCP and shared-buffer implementations. The CLI and local browser bridge use TCP. The optional native C99 library supports C/C++, Rust and explicit Python native calls for both APIs. Both TCP implementations speak DS01; shared buffers use a separate documented memory format. No source from the unlicensed DirtyDataSharing repository is included.

## Design scope

Keep the basic connection usable without a broker, schema generator or background service. The library supplies message boundaries, configured bounds and explicit I/O deadlines; applications decide what their payloads mean and what confirmation an experiment needs. The CLI and local console help inspect that connection without writing a separate test client.

The current implementations cover Python, C, C++ and Rust on the desktop platforms recorded in the [support matrix](platforms.md). A MATLAB shared-buffer reader exists as MEX source only; it has not been built or run. MATLAB runtime validation and a bounded-memory ESP32 example remain priorities. Swift, Android and other adapters should follow concrete workflows and device validation. A language or device appearing in the roadmap is not an existing support claim.

This scope is experimental data exchange, not hard real-time scheduling or safety-critical control. Preserve explicit connection failures rather than silently reconnecting and replaying an experiment command whose delivery is uncertain.

## Layers

```text
Python API / CLI / local browser bridge     C / C++ / Rust / Python NativeChannel
                  |                                          |
       Python standard-library sockets          C ABI + POSIX native sockets
                  |                                          |
                  +----------- DS01 over IPv4 TCP ------------+
```

The [public header](../include/dshare.h) defines the exact ABI and status values. The [wire protocol](protocol.md) defines bytes exchanged between peers. These are separate contracts: pointers and native C structs never travel over the connection.

The channel implementations have no background worker threads, broker, discovery service or automatic reconnect. Calls appear blocking to the caller; socket readiness and monotonic deadlines implement timeouts internally. Each channel accepts one peer. `DS_LISTEN` opens a listener, accepts one connection and closes the listener. It is not a multi-client server. The local HTTP bridge runs separate request threads; it is a client of the channel API, not part of the native core.

Use one caller per native channel. Python serializes operations with a lock, including close; it does not add simultaneous send/receive on one handle. Its I/O deadline starts after acquiring that lock and excludes argument conversion and return allocation. A call waiting for the lock is not bounded by the I/O timeout.

## Ownership and failure

The caller owns send and receive buffers. `DS_OK` from `ds_send` permits reusing the send buffer; it does not acknowledge remote receipt or processing. Applications needing confirmation must send their own acknowledgement message.

`ds_recv` reports the required size with `DS_BUFFER_SMALL` and retains the pending frame. Retry with sufficient capacity. Bounds are configured independently at each endpoint, so configure compatible maxima. An oversized local send is rejected; an oversized incoming frame invalidates the connection.

An idle timeout can be retried. A timeout after any frame bytes have transferred invalidates the connection, preventing an ambiguous retry from corrupting framing or replaying part of a message. A header retained after `DS_BUFFER_SMALL` counts as a partially transferred frame. Call `ds_close` on an invalidated handle to release it. There is no automatic replay or exactly-once processing guarantee.

## Interoperability boundary

Both APIs copy payload bytes. They leave payload schemas to applications. Agree on numeric types, byte order, shapes and schema versions; do not exchange compiler-dependent struct layouts, object pointers, mutexes or language-owned containers.

A narrow C ABI allows direct C/C++ calls and thin native bindings. Rust uses `extern "C"`; explicit Python native calls use `ctypes`. Default Python calls implement DS01 directly and require no native binary. Swift could import C, and Android's JVM languages could use JNI; those adapters remain planned. See [platform status](platforms.md).

An optional numeric-array envelope may later standardize dtype, shape, byte order and array order for a particular lab workflow. No such envelope or automatic array conversion is implemented today. It must remain separate from the byte-message core and be verified across its participating languages.

## Named shared-buffer path

```text
Python SharedBuffer                    C / C++ / Rust / Python NativeSharedBuffer
        |                                             |
stdlib ctypes + mmap + flock             dshare_shared.h + native implementation
        |                                             |
        +------ POSIX named bytes + stable file lock --+
```

`SharedBuffer.create` exclusively creates a fixed-size, initially zero-filled object. `open` attaches to an existing object; both keep a persistent mapping until close. Each read/write copies a bounds-checked range under a shared/exclusive cross-process file lock. `read_into` reuses caller storage. This is a snapshot API with no queue, notification or zero-copy view; multiple calls are not one transaction.

Close detaches without removing the name. The owner explicitly unlinks after peers finish; existing mappings survive unlink, and later recreation produces a distinct object. Stable private lock sidecars remain after unlink. A process dying mid-write can leave partial bytes despite automatic OS lock release. Reinitialize or recreate before trusting that state. Open fresh handles after `fork`.

Shared-buffer timeouts bound only file-lock contention: `-1` waits, `0` makes one attempt, positive values use a monotonic deadline. They exclude byte copying, allocation, OS setup and Python's per-handle thread-lock wait. Use one caller per native handle; Python serializes calls and close. No automatic reconnect, resize, cleanup or recovery protocol is added.

The [shared-memory guide](shared-memory.md) explains ownership and examples. [`dshare_shared.h`](../include/dshare_shared.h) defines the separate C ABI; the [format contract](shared-memory-format.md) defines the portable 128-byte header, naming and locks. This new format does not attach to the original Boost/native-struct object. It targets same-user desktop macOS/Linux processes; other platform shared-memory mechanisms are unimplemented. A future zero-copy API would need explicit acquire/release ownership and is outside these copying calls.

## Build and load the existing bindings

Run commands from the repository root. Python's default backend, [CLI](cli.md) and [browser tool](web.md) need no CMake build. Install the local Python distribution with `python3 -m pip install .`; there is no published package yet.

For native C/C++ and Rust, first build the C library and C/C++ examples:

```sh
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release -DDSHARE_BUILD_EXAMPLES=ON -DDSHARE_BUILD_TESTS=ON
cmake --build build
ctest --test-dir build --output-on-failure --no-tests=error
```

The C++ wrapper is [dshare.hpp](../include/dshare.hpp); include it and link `dshare`. CMake supplies both include paths and the shared-library link to its example targets. Run `build/dshare_cpp_receive tcp://127.0.0.1:7001` in one terminal, then promptly run `build/dshare_cpp_send tcp://127.0.0.1:7001 "hello"` in another. The example's open timeout is five seconds.

For Python 3.9 or later, examples can run from the source checkout without installing. Set this in each terminal:

```sh
export PYTHONPATH="$PWD/bindings/python"
```

Start `python3 examples/python/receive.py tcp://127.0.0.1:7001`, then run `python3 examples/python/send.py tcp://127.0.0.1:7001 "hello"` in the other terminal. Default `connect`/`listen` calls always use the standard-library Python backend; there is no automatic native-library discovery or fallback decision for those calls.

To use the C library explicitly, choose `dirtyshare.native_connect`, `dirtyshare.native_listen`, `dirtyshare.NativeChannel` or `dirtyshare.NativeSharedBuffer`. `DSHARE_LIBRARY` selects its shared library, for example `export DSHARE_LIBRARY="$PWD/build/libdshare.dylib"` on macOS or `$PWD/build/libdshare.so` on Linux. The variable does not affect default Python APIs, build the library or install a binary.

For Rust, the crate links the same C shared library. Set an absolute build directory and build its examples before starting either peer:

```sh
export DSHARE_LIB_DIR="$PWD/build"
cargo test --manifest-path bindings/rust/Cargo.toml
cargo build --manifest-path bindings/rust/Cargo.toml --examples
```

Run `bindings/rust/target/debug/examples/receive tcp://127.0.0.1:7001` and `bindings/rust/target/debug/examples/send tcp://127.0.0.1:7001 "hello"` in separate terminals. The build script adds the selected library directory to the runtime search path on macOS/Linux. Keep the shared library there when running these binaries.

Any sender can communicate with any receiver above because they share DS01 framing. Each receive example accepts one connection and one message, then exits. For the integration check after building C++ and Rust examples:

```sh
export DSHARE_BUILD_DIR="$PWD/build"
python3 tests/test_bindings.py
```

The Python path above must also be set for that check. `DSHARE_LIBRARY` selects the native artifact for native interoperability checks. These native build instructions cover local macOS/Linux development; they are not mobile deployment instructions.
