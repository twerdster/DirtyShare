<p align="center">
  <img src="assets/branding/dshare-logo-v1.png" width="132" alt="DirtyShare dancing logo">
</p>

<h1 align="center">DirtyShare</h1>
<p align="center"><strong>Simple connections for research code. 🕺</strong><br>Move measurements between scripts, native programs, and lab devices. Get back to the experiment.</p>
<p align="center"><a href="https://twerdster.github.io/DirtyShare/">Project website</a> · <a href="https://github.com/twerdster/DirtyShare">GitHub repository</a></p>

<p align="center">
  <a href="CHANGELOG.md"><img src="assets/badges/status.svg" alt="Status: alpha"></a>
  <a href="LICENSE"><img src="assets/badges/license.svg" alt="License: MIT"></a>
  <a href="https://github.com/twerdster/DirtyShare/actions/workflows/ci.yml"><img src="https://github.com/twerdster/DirtyShare/actions/workflows/ci.yml/badge.svg" alt="CI workflow status"></a>
</p>
<p align="center">
  <a href="#languages"><img src="assets/badges/c.svg" alt="C core"></a>
  <a href="#languages"><img src="assets/badges/cpp.svg" alt="C++ wrapper"></a>
  <a href="#languages"><img src="assets/badges/rust.svg" alt="Rust native binding"></a>
  <a href="#languages"><img src="assets/badges/python.svg" alt="Python standard-library API"></a>
  <a href="docs/cli.md"><img src="assets/badges/cli.svg" alt="CLI: included"></a>
  <a href="docs/web.md"><img src="assets/badges/web.svg" alt="Web: included"></a>
  <a href="#languages"><img src="assets/badges/matlab.svg" alt="MATLAB: planned"></a>
  <a href="#languages"><img src="assets/badges/swift.svg" alt="Swift: planned"></a>
  <a href="#languages"><img src="assets/badges/kotlin.svg" alt="Kotlin: planned"></a>
</p>
<p align="center">
  <a href="docs/platforms.md"><img src="assets/badges/macos.svg" alt="macOS: local tests"></a>
  <a href="docs/platforms.md"><img src="assets/badges/linux.svg" alt="Linux: CI target"></a>
  <a href="docs/platforms.md"><img src="assets/badges/ios.svg" alt="iOS: planned"></a>
  <a href="docs/platforms.md"><img src="assets/badges/android.svg" alt="Android: planned"></a>
  <a href="docs/platforms.md"><img src="assets/badges/esp32.svg" alt="ESP32: planned"></a>
</p>

<p align="center"><a href="#quick-start">Quick start</a> · <a href="#four-operations-demo">Four operations</a> · <a href="#python-api">Python API</a> · <a href="docs/cli.md">CLI</a> · <a href="docs/web.md">Web console</a> · <a href="#optional-native-sdk">Native SDK</a> · <a href="docs/roadmap.md">Roadmap</a></p>

DirtyShare is for the small connections in a research setup: acquisition code sending measurements to an analysis script, a prototype passing results to another language, or a researcher checking what a peer actually sent. Two known programs exchange complete byte messages over TCP on one computer or a trusted lab network.

One Python package includes the library, `dirtyshare` command and local browser console. The default implementation uses Python's standard library, with no runtime dependencies, native build or CLI/web extras. Start with bytes, choose your own payload format, and inspect messages with the included tools.

C, C++ and Rust can use the optional native SDK. Both implementations share the documented DS01 protocol, so a Python sender can talk to a C++ or Rust receiver.

**Early alpha:** API and protocol compatibility may change. Local verification covers macOS, and hosted Linux CI has passed. Current workflow status appears above. Mobile/ESP32 packaging, MATLAB and shared-memory transport are planned. No package has been published to PyPI. See [platform status](docs/platforms.md).

## For the small connections in your experiment

| Research task | Use DirtyShare for |
| --- | --- |
| Acquisition program → analysis script | Send a measurement or a bounded batch from C/C++/Rust to Python |
| One script → another | Pass JSON metadata or agreed binary bytes over one persistent connection |
| Check an unfamiliar peer | Send a known payload with the CLI; inspect text, hex or base64 in the local console |
| MATLAB ↔ instrument or ESP32 | Priority roadmap work; adapters and device validation are **not available yet** |

The promise is a short setup path, an understandable protocol and visible messages. You do not need a broker, generated schemas or a background service. The [research scope](docs/research.md) defines the intended workflows and limits; the [lab walkthrough](docs/lab-stream.md) sends simulated measurements and confirms they were processed.

DirtyShare fits a few known peers with small messages and application-controlled encoding. Discovery, many subscribers, durable delivery, remote authentication and hard real-time control call for different infrastructure. This library does not provide experiment storage or a safety-critical control layer.

## Quick start

From this checkout, with Python 3.9 or newer:

```sh
python3 -m pip install .
```

Or install directly from the public repository:

```sh
python3 -m pip install "git+https://github.com/twerdster/DirtyShare.git"
```

Start a receiver in one terminal:

```sh
dirtyshare recv tcp://127.0.0.1:9000 --timeout-ms -1
```

Send from another:

```sh
dirtyshare send tcp://127.0.0.1:9000 "hello from DirtyShare"
```

Or open the local browser console:

```sh
dirtyshare web
```

The web command serves `http://127.0.0.1:8765/` and opens a browser. It uses a local Python HTTP-to-TCP bridge; the browser does not open raw TCP sockets. The demo performs a real DS01 TCP echo round trip. Use `--no-browser` to open the printed URL yourself.

[![DirtyShare local web console](docs/images/console-preview.jpg)](docs/web.md)

The [CLI guide](docs/cli.md) covers files, standard input, hex/base64 and output formats. The [web guide](docs/web.md) covers channels, HTTP routes and loopback-only access. Both tools are part of the same install. For repeated measurements on one connection, run the [two-terminal lab example](docs/lab-stream.md).

## Four operations demo

The [interactive walkthrough](https://twerdster.github.io/DirtyShare/#demo) shows each operation beside its Python call. For an actual TCP exchange, run the [two-terminal example](docs/four-operations.md):

```sh
# Terminal one, from this checkout after installation:
python3 examples/python/four_operations.py receive

# Terminal two:
python3 examples/python/four_operations.py send
```

The sender prints:

```text
OPEN     tcp://127.0.0.1:9003
SEND     {"temperature_C":23.4}
RECEIVE  ACK temperature_C=23.4
CLOSE    channel released
```

Python opens a channel with `connect()` or `listen()`, sends with `send()`, receives with `recv()` and closes with `close()`. The example closes explicitly in `finally` and validates the acknowledgement. Its temperature value is simulated; its connection is real TCP.

## Python API

```python
import dirtyshare

with dirtyshare.connect("tcp://127.0.0.1:9000") as channel:
    channel.send(b"hello")
```

A receiver uses `dirtyshare.listen(endpoint, timeout_ms=-1)` and `channel.recv()`. Start the CLI receiver again to try the Python sender above. Existing `import dshare` remains compatible; `dirtyshare` is the primary user-facing name.

- Each listener accepts one peer; a channel can carry multiple messages.
- Default message limit: 1 MiB. Default operation timeout: five seconds; `-1` waits indefinitely.
- Payloads are bytes, including empty messages. Arrays and structured data need an agreed encoding.
- Send success permits reusing the source buffer; it does not confirm remote processing.
- Partial-frame failure closes the channel. Reconnection and acknowledgements are application decisions.

For another device, listen on `0.0.0.0` and connect to its LAN IPv4 address. DS01 TCP is plaintext and unauthenticated; use trusted peers or an appropriate secure channel. The browser bridge stays local. See [security](SECURITY.md).

## Languages

| Language | Entry point | State |
| --- | --- | --- |
| Python | [`dirtyshare`](bindings/python/dirtyshare), compatible `dshare` | Standard-library backend by default |
| C | [`dshare.h`](include/dshare.h) | Optional native C99 implementation |
| C++ | [`dshare.hpp`](include/dshare.hpp) | Native RAII wrapper |
| Rust | [`dshare`](bindings/rust) | Safe wrapper over the C ABI |
| MATLAB | MEX adapter | Planned |
| Swift | C module and convenience wrapper | Planned |
| Kotlin | Android JNI adapter | Planned |

Python can explicitly select `NativeChannel`, `native_connect` or `native_listen` after building the C library. `DSHARE_LIBRARY` selects that optional binary; it does not affect default Python channels. See [architecture and loading instructions](docs/architecture.md).

## Optional native SDK

Use CMake 3.20+ and a C99 compiler; C++ examples also need C++11. The current native backend targets POSIX macOS/Linux.

```sh
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build
ctest --test-dir build --output-on-failure
```

The native C API has four operations:

```c
ds_open(endpoint, role, max_message_bytes, timeout_ms, &channel);
ds_send(channel, bytes, size, timeout_ms);
ds_recv(channel, buffer, capacity, &received_or_required, timeout_ms);
ds_close(channel);
```

`DS_LISTEN` accepts one connection; `DS_CONNECT` connects. The caller owns buffers. An undersized receive reports the required size and retains the message. Use one caller per native handle. See [the header](include/dshare.h) for statuses and deadlines.

Run the C/C++ pairs in [examples](examples), or build the Rust examples against the same library:

```sh
export DSHARE_LIB_DIR="$PWD/build"
cargo build --manifest-path bindings/rust/Cargo.toml --examples
```

CMake installation exports `dshare::dshare` for `find_package(dshare CONFIG REQUIRED)`. The [architecture guide](docs/architecture.md) has complete build, linking and example commands. Python/CLI/web use does not require these native steps.

## Protocol and naming

Each TCP frame is `DS01` + a little-endian uint32 length + payload bytes. Implementations enforce configured bounds and preserve message boundaries. The [protocol specification](docs/protocol.md) and [standalone Python client](examples/python/protocol_client.py) describe independent interoperability.

DirtyShare is the confirmed project name; `dirtyshare` is its Python distribution, import and command name. Native `ds_*`, `libdshare`, C++ and Rust names stay unchanged. The [naming record](docs/naming.md) explains the registry checks and why a plain DDS name would be confusing: [OMG DDS](https://www.omg.org/omg-dds-portal/) already names an established middleware standard. Registry observations do not reserve a name.

## Development and verification

See [CONTRIBUTING.md](CONTRIBUTING.md) for native, Python, CLI, web and installed-wheel checks. The [verification record](docs/verification.md) lists local checks, the successful Pages deployment, and the hosted Linux result. Local SVG badges distinguish tested work from planned targets; the CI badge tracks the live workflow status.

Shared memory, typed-array helpers, Windows validation and mobile/embedded adapters are tracked in the [roadmap](docs/roadmap.md).

The GitHub Pages landing page is built from [site/](site) with `python3 tools/build_site.py`. Its deployment and update workflow is documented in [GitHub Pages](docs/github-pages.md).

## Origins and license

Inspired by [DirtyDataSharing](https://github.com/twerdster/DirtyDataSharing). This is an original implementation; its source is not copied from or relicensed out of that repository. Earlier benchmarks of that experiment are not performance measurements of DirtyShare. This library has not yet had its own throughput benchmark.

The official 🕺-inspired icon and [generation record](assets/branding) are preserved. Local badges can be refreshed with `python3 tools/update_badges.py` using [Shields.io](https://shields.io/).

[MIT license](LICENSE) for this new implementation and project files.
