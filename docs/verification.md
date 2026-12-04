# Local verification

Checked 4 December 2026 on macOS 15.1.1, Apple M3 Max, Apple Clang 16.0.0 and CMake 4.0.3. The original local results are below. Initial hosted Ubuntu CI and GitHub Pages deployment subsequently passed; the macOS hosted job was queued at handoff.

| Check | Result | What it establishes |
|---|---|---|
| CMake Release configure/build | Passed | C99 shared library, C examples and C++11 examples compile |
| CTest core suite | 16 cases passed | TCP framing, binary/empty messages, bounds, retained undersized receives, timeout behavior, malformed peers, closure and argument validation |
| Native Python binding suite | 8 cases passed, zero skips | Explicit ctypes request/reply and resource/error behavior; C++↔Python and Rust↔Python exchange |
| Standalone protocol suite | 3 cases passed | Pure Python wire example interoperates with native library; valid fragmented frames and oversized-length rejection |
| Default Python backend | 16 cases passed, zero skips | Pure/native interoperability in both directions, no-native-library operation, framing, bounds, polling and deadlines |
| CLI suite | 7 cases passed | Help, text/binary/hex/base64, file/stdin sources, raw output, multi-message receive and preserving existing output on failed receive |
| Web suite | 7 cases passed | Real TCP channel lifecycle, bidirectional 1 MiB echo, HTTP token/Host/Origin guards, bounds and static-file containment |
| Installed wheel suite | 4 cases passed | Isolated installation outside checkout; imports, assets, CLI binary send/receive and packaged web echo without native paths |
| Distribution build and Twine check | Passed | Portable wheel and source archive build; metadata/readme checks pass; no publishing performed |
| Cargo test | Passed, zero unit cases | Rust crate and documentation-test targets build; this is not extra behavioral coverage |
| Cargo examples | Passed | Rust sender and receiver compile; they are exercised by the binding suite above |
| CMake install/export consumer | Passed | Separate C++ project finds the installed package and headers, links dshare::dshare, and runs against the installed shared library |

Total: **61 integration cases**. Binary payloads include embedded NUL and non-UTF-8 bytes. Interoperability cases use actual executables and loopback TCP connections.

Native-build command outputs are stored in `build/verification.json`; current CLI/web/source checks are in `build/cli-web-verification.json`, and distribution hashes and installed results are in `build/package-verification.json`. CTest retains `build/Testing/Temporary/LastTest.log`. The install smoke test lives under `build/consumer-smoke/`, with the staged installation under `build/install-smoke/`. These generated build artifacts are ignored by Git.

## Research revision and startup correction

The research-focused site revision fc92548 was published by [Pages run 47361817795](https://github.com/twerdster/DirtyShare/actions/runs/47361817795); the updated public page returned HTTP 200 and was visually checked. Five site artifact checks and four updated installed-wheel cases passed locally.

Main b84eb8e added an eighth web case proving that startup and an actual TCP echo do not require reverse DNS. Its [CI run 47365231039](https://github.com/twerdster/DirtyShare/actions/runs/47365231039) passed on both macOS and Ubuntu, including installed-wheel checks. Main therefore has 62 cases in that configured runtime matrix; the original 61-case local snapshot above remains historical. The preceding macOS startup failure motivated the correction, but its exact blocked stack was not captured.

The separate [research-user trials](research-trials.md) record three Claude rounds, clean-installed acceptance and two unmerged draft PRs. Their combined-tree results are separate from main and from the original native verification above.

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
python3 tests/test_shared.py --native --c build/dshare_shared --cpp build/dshare_cpp_shared --rust bindings/rust/target/debug/examples/shared_buffer
python3 tests/test_cli.py
python3 tests/test_web.py
python3 tests/test_install.py --wheel dist/dirtyshare-0.1.0.dev0-py3-none-any.whl
```

Core tests take an explicit shared-library path through CTest. The binding tests use the source-checkout Python package and the default build directories; environment overrides are documented in [architecture](architecture.md).

## Poll-test correction

Two initial zero-timeout test assertions assumed a peer send meant bytes were already queued at the receiver. The corrected tests use bounded select/MSG_PEEK readiness checks before asserting polling outcomes; production code was unchanged. The corrected backend suite passed all 16 cases. Initial failure output is preserved in `build/cli-web-initial-failure.json`.

## Browser and package verification

Browser QA exercised send/receive against a separate TCP peer, a real echo demo, CLI help and desktop/390px mobile layouts. The mobile document width matched its viewport, with no horizontal overflow. A [desktop screenshot](images/console-preview.jpg) records the actual interface. Displayed demo timings include setup and are diagnostic rather than benchmark results. The owned preview server was stopped after QA.

The `py3-none-any` wheel includes the pure Python runtime, CLI and browser assets; no shared library or required runtime dependency is bundled. Four installed checks ran in a temporary environment outside the checkout with source/native path overrides removed. Native APIs remain explicit and require their separate binary. A task-local runtime environment can be prepared at `.venv/` without global installation.

## Remaining evidence gaps

Initial hosted Ubuntu CI passed the core, binding, CLI/web and installed-wheel checks on aa9410d. [CI run](https://github.com/twerdster/DirtyShare/actions/runs/47356718850). The macOS hosted job remained queued at handoff; macOS local verification above is complete. iOS, Android, ESP32, Windows, verified MATLAB, Swift/Kotlin packaging and typed array helpers remain planned. No PyPI package is published. Named shared buffers and a new exploratory benchmark are recorded below. Earlier DirtyDataSharing benchmarks do not measure this implementation.

## GitHub Pages publication

Five new site build/artifact checks passed. Desktop and 390px mobile browser checks verified examples, copy controls, UTF-8 frame encoding and the absence of horizontal overflow. [Pages run 47356718907](https://github.com/twerdster/DirtyShare/actions/runs/47356718907) successfully published aa9410d to [the live website](https://twerdster.github.io/DirtyShare/); public HTTP 200 and browser rendering were verified. A fresh temporary Python environment also installed the public GitHub URL and ran the installed CLI. The static website does not run the local Python console.

## Named shared buffers

The new local runtime matrix has **80 test methods**: 16 native core, 8 binding, 3 protocol, 16 default TCP, 7 CLI, 8 web, 17 shared-buffer and 5 installed-wheel. The shared suite uses both Python backends and actual C/C++/Rust helpers with zero skips when explicitly requested. It checks cross-process byte ranges, concurrent writes, metadata rejection, bounds/collisions, timeouts and process-death lock release, fork rejection, zero-initialization and explicit lifecycle. A test harness initially failed to clean up intentionally corrupted name metadata; the owned header is now restored before cleanup. Failure evidence was retained and the one residual test object recovered and unlinked.

A clean CMake install/export C++11 consumer of dshare_shared.hpp passed create/write/read/size/close/unlink. A fresh installed wheel exchanged shared bytes between separate isolated Python processes without a native library. MATLAB reader MEX source has not been built or run in MATLAB. [Ubuntu CI](https://github.com/twerdster/DirtyShare/actions/runs/47399390372) passed all 80 runtime methods on 70e7f2d, including shared interoperability and the installed wheel. The new macOS job is queued; local macOS checks passed.

[Performance results](shared-memory-performance.md) and raw samples measure 36 completed cached-buffer Python handoff+ack trials. The original source's old benchmark remains separate. New source-checkout and installed-wheel tests establish behavior; benchmark results do not establish untested platforms.
