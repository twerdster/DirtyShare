# Local verification

Checked 4 December 2026 on macOS 15.1.1, Apple M3 Max, Apple Clang 16.0.0 and CMake 4.0.3. The original local results are below. Initial hosted Ubuntu CI and GitHub Pages deployment subsequently passed; the macOS hosted job was queued at handoff.

| Check | Result | What it establishes |
|---|---|---|
| CMake Release configure/build | Passed | C99 shared library, C examples and C++11 examples compile |
| CTest core suite | 16 cases passed | TCP framing, binary/empty messages, bounds, retained undersized receives, timeout behavior, malformed peers, closure and argument validation |
| Native Python binding suite | 8 cases passed, zero skips | Explicit ctypes request/reply and resource/error behavior; C++↔Python and Rust↔Python exchange |
| Standalone protocol suite | 3 cases passed | Pure Python wire example interoperates with native library; valid fragmented frames and oversized-length rejection |
| Default Python backend | 16 cases passed, zero skips | Pure/native interoperability in both directions, no-native-library operation, framing, bounds, polling and deadlines |
| CLI suite | 17 cases passed | Help, text/binary/hex/base64, file/stdin sources, raw output, multi-message receive, preserving existing output on failed receive, and one-shot send teardown (peer-sends-first, late reader as connector and as `--listen`, continuous sender, peer reset, 0/finite/-1 close-wait, interrupted reads honoring the bound) and a bounded readiness-helper check |
| Web suite | 8 cases passed | Real TCP channel lifecycle, bidirectional 1 MiB echo, HTTP token/Host/Origin guards, bounds, static-file containment and startup/echo without reverse DNS |
| Installed wheel suite | 4 cases passed | Isolated installation outside checkout; imports, assets, CLI binary send/receive and packaged web echo without native paths |
| Distribution build and Twine check | Passed | Portable wheel and source archive build; metadata/readme checks pass; no publishing performed |
| Cargo test | Passed, zero unit cases | Rust crate and documentation-test targets build; this is not extra behavioral coverage |
| Cargo examples | Passed | Rust sender and receiver compile; they are exercised by the binding suite above |
| CMake install/export consumer | Passed | Separate C++ project finds the installed package and headers, links dshare::dshare, and runs against the installed shared library |

Total: **72 integration cases** (61 originally, plus 1 web DNS-denial case and 10 CLI teardown/helper cases). Binary payloads include embedded NUL and non-UTF-8 bytes. Interoperability cases use actual executables and loopback TCP connections.

Native-build command outputs are stored in `build/verification.json`; current CLI/web/source checks are in `build/cli-web-verification.json`, and distribution hashes and installed results are in `build/package-verification.json`. CTest retains `build/Testing/Temporary/LastTest.log`. The install smoke test lives under `build/consumer-smoke/`, with the staged installation under `build/install-smoke/`. These generated build artifacts are ignored by Git.

## Repeat the relevant checks

From the project root:

```sh
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build
ctest --test-dir build --output-on-failure --no-tests=error
cargo test --manifest-path bindings/rust/Cargo.toml
cargo build --manifest-path bindings/rust/Cargo.toml --examples
python3 tests/test_bindings.py
python3 tests/test_protocol.py
python3 tests/test_python_backend.py
python3 tests/test_cli.py
python3 tests/test_web.py
python3 tests/test_install.py --wheel dist/dirtyshare-0.1.0.dev0-py3-none-any.whl
```

Core tests take an explicit shared-library path through CTest. The binding tests use the source-checkout Python package and the default build directories; environment overrides are documented in [architecture](architecture.md).

## Poll-test correction

Two initial zero-timeout test assertions assumed a peer send meant bytes were already queued at the receiver. The corrected tests use bounded select/MSG_PEEK readiness checks before asserting polling outcomes; production code was unchanged. The corrected backend suite passed all 16 cases. Initial failure output is preserved in `build/cli-web-initial-failure.json`.

## CLI send teardown correction

A practical trial found that `dirtyshare send` exited 0 while a peer that had sent a command first got "connection reset" and lost the frame. Closing with unread inbound data resets the connection. A raw-socket reproduction (512 KiB frame, peer sends first, 20 runs per shape) lost 20/20 frames when the peer read after the CLI exited, 16/20 when it read immediately, and 5/20 with `send --listen`. The CLI exited 0 every time. With the half-close-and-drain teardown, all three shapes delivered 20/20, from both the source tree and a fresh environment with the built wheel installed. Two of the new CLI cases (late reader, peer reset) were also run against the previous CLI code, and both failed there: `ConnectionResetError`, and exit 0 after a reset.

Rerun for this change on macOS (Python 3.14): CTest core 16, default backend 16 (native library built, zero skips), protocol 3, CLI 14, web 8 and installed wheel 4, all passing. In the native binding suite, the 4 explicit ctypes cases passed. Its 4 C++/Rust cross-language cases were skipped because their example executables were not built; this change does not touch them. Twine, Cargo and the CMake consumer were not rerun.

Review follow-up: the teardown loop retried `InterruptedError` from `recv_into` without checking its absolute expiry, so repeated interrupted reads could evade a finite bound, including 0. Python normally retries EINTR itself, so this is a narrow contract hole. Interrupted reads now fall through to the expiry check. A regression substitutes a socket whose reads are always interrupted and caps calls, so old code fails promptly instead of hanging: against the previous teardown it failed both the 0 and 200 ms cases in 7 ms; the corrected code returns within the bound. Wording now states that `0` makes at most one nonblocking read of up to 64 KiB rather than draining all queued bytes.

Test-harness follow-up: `wait_queued` could spin forever when MSG_PEEK kept returning a short prefix or EOF; a socket timeout does not bound repeatedly readable data. It now has an absolute monotonic deadline and raises on EOF. Run in a subprocess against a stuck peer, the old helper was still running when killed at 4 s for both cases, while the new one failed in 1.0 s (prefix) and immediately (EOF). Late-reader cases now use 32 KiB rather than 512 KiB, so they do not depend on large OS socket buffers. A new case covers the original `send --listen` role with a peer that sends first and reads late; both late-reader cases failed with `ConnectionResetError` against the pre-fix CLI. The continuous-pump worker is stopped in `finally` and asserted to have terminated, and spawned CLI processes are reaped on failure.

## Browser and package verification

Browser QA exercised send/receive against a separate TCP peer, a real echo demo, CLI help and desktop/390px mobile layouts. The mobile document width matched its viewport, with no horizontal overflow. A [desktop screenshot](images/console-preview.jpg) records the actual interface. Displayed demo timings include setup and are diagnostic rather than benchmark results. The owned preview server was stopped after QA.

The `py3-none-any` wheel includes the pure Python runtime, CLI and browser assets; no shared library or required runtime dependency is bundled. Four installed checks ran in a temporary environment outside the checkout with source/native path overrides removed. Native APIs remain explicit and require their separate binary. A task-local runtime environment can be prepared at `.venv/` without global installation.

## Remaining evidence gaps

Initial hosted Ubuntu CI passed the core, binding, CLI/web and installed-wheel checks on aa9410d. [CI run](https://github.com/twerdster/DirtyShare/actions/runs/47356718850). The macOS hosted job remained queued at handoff; macOS local verification above is complete. iOS, Android, ESP32, Windows, MATLAB, Swift/Kotlin packaging, shared-memory transport and typed array helpers remain planned. No PyPI package is published, and this library has not had a throughput/latency benchmark. Earlier DirtyDataSharing benchmarks do not measure this implementation.

## GitHub Pages publication

Five new site build/artifact checks passed. Desktop and 390px mobile browser checks verified examples, copy controls, UTF-8 frame encoding and the absence of horizontal overflow. [Pages run 47356718907](https://github.com/twerdster/DirtyShare/actions/runs/47356718907) successfully published aa9410d to [the live website](https://twerdster.github.io/DirtyShare/); public HTTP 200 and browser rendering were verified. A fresh temporary Python environment also installed the public GitHub URL and ran the installed CLI. The static website does not run the local Python console.
