# DirtyShare development workflow

Read SUMMARY.md first and README.md for the current scope, commands and support matrix. Keep these context files synchronized whenever behavior, commands, evidence or support status changes; re-review before any commit.

## Scope and interface

Serve small research connections between known peers: acquisition code to analysis scripts, bounded measurements/results, and CLI/console inspection. Read docs/research.md for the product contract and docs/lab-stream.md for the runnable simulated measurement pair. Keep raw bytes and the four-operation API central. MATLAB and bounded-memory ESP32 trials have priority over broad mobile adapters or general middleware features. Never imply those planned targets are implemented, or that a completion acknowledgement guarantees durable storage.

The confirmed brand/distribution/CLI is: DirtyShare / dirtyshare. Use this name in user-facing material; the local project folder remains dshare. Preserve native ds_* ABI, libdshare, C++/Rust names and dshare import compatibility. The ROOT pyproject.toml is canonical; Python source is under bindings/python. Default Channel/connect/listen uses pure standard-library sockets; optional NativeChannel/native_connect/native_listen selects ctypes explicitly. No automatic native fallback or mandatory C build. Public C ABI in include/dshare.h remains four operations, one peer, one caller per handle; no C++ exceptions or Rust panics cross it. Shared memory and mobile/embedded adapters remain planned.

Preserve message boundaries, zero-length messages, bounds checks, caller buffer ownership and explicit timeout/connection semantics. Receive-buffer-too-small keeps the pending message. Partial-frame failure invalidates the channel; do not silently reconnect or replay uncertain deliveries. Keep numeric IPv4-only limitations explicit until expanded.

## Build and validation

For the research example, install the package, run `python3 examples/python/lab_stream.py receive` in one terminal and `python3 examples/python/lab_stream.py send` in another. Both peers must agree on `--count` and endpoint. The example caps frames at 4 KiB, checks records, waits for an explicit end/ack exchange, and does not reconnect/replay. Its initial listener wait is indefinite; subsequent I/O uses five-second deadlines. Keep actual-use feedback separate from claims of platform or hardware validation.

Use CMake 3.20+, `cmake -S . -B build -DCMAKE_BUILD_TYPE=Release`, `cmake --build build`, and `ctest --test-dir build --output-on-failure`. Build Rust examples with `cargo build --manifest-path bindings/rust/Cargo.toml --examples`, then run `python3 tests/test_bindings.py` and `python3 tests/test_protocol.py`. Explicit native source-checkout Python loading finds build/libdshare automatically; use DSHARE_LIBRARY for an alternate native library. Default Python channels do not load it. Tests should use loopback and short bounded operations. Do not repeat old performance runs unless a new question justifies them.

Current evidence: 61 local integration cases, including 16 native core, 8 native binding, 3 protocol example, 16 pure backend, 7 CLI, 7 web and 4 installed wheel cases. Native suites explicitly import dshare._native so changing the default cannot silently remove C coverage. Cargo has no independent unit cases. Test polling preconditions with readiness/peek, not sleeps or assumptions that send means delivery. Keep failure evidence alongside corrections.

Python/CLI/web checks: `python3 tests/test_python_backend.py`, `python3 tests/test_cli.py`, `python3 tests/test_web.py`. Build distributions from ROOT (`python -m build` with PyPA build installed); test `python3 tests/test_install.py --wheel dist/dirtyshare-0.1.0.dev0-py3-none-any.whl`. The installer creates an isolated environment outside the checkout, unsets source/native-path overrides, and tests installed imports/assets/CLI/web. Keep the wheel tagged py3-none-any only while native binaries remain optional and unbundled.

Local console UI source lives in bindings/python/dshare/web/static; serve through the actual gateway, not an unrelated static-only preview. It binds loopback, checks Host/Origin, requires a process-local X-DirtyShare-Token on POST, bounds payload/time and rejects busy channel operations. Preserve these guards. The browser talks HTTP to Python; it cannot open raw TCP directly. Stop owned previews after QA. This local tool is distinct from the public GitHub Pages landing page.

Gateway startup binds numerically without HTTPServer's reverse-DNS display-name lookup. Preserve that property: a loopback console must not wait for a resolver merely to print its URL. The web suite now has 8 cases, including DNS-denial with a real echo. Installed startup failures must preserve child status/stdout/stderr after terminating the child and joining the stdout reader; do not race communicate() against an active pipe reader or hide failures by just extending the deadline.

Main b84eb8e passed hosted macOS and Ubuntu CI. Read docs/research-trials.md before continuing the two unmerged practical-use PRs. Their source changes and validation belong to those branches until merged; do not describe them as main behavior. Preserve both sets of CLI tests and context/docs when reconciling the overlapping additions. The combined uncommitted tree passed 57 affected cases, with native core/C++/Rust evidence kept separate. No Claude process or preview launched for these trials remains active.

## GitHub Pages

The user authorized https://github.com/twerdster/DirtyShare and https://twerdster.github.io/DirtyShare/. The permitted GitHub identity was verified before account-dependent work. Use the repository's Pages workflow and GitHub Actions hosting; do not register a separate hosting service or change the personal GitHub Pages repository. Sources are site/; build with `python3 tools/build_site.py`, validate with `python3 tests/test_site.py --site build/site`. Keep asset URLs relative to the project subpath and support labels grounded in actual results. Verify actual deployment and the public page before reporting success. Re-review this file and SUMMARY.md before each commit and update status/handoff context explicitly. Keep personal local paths, execution IDs, credentials, environments and binaries out of public commits.

Initial publication succeeded: Pages run 47356718907 deployed aa9410d, public HTTP/browser verification passed, and a clean GitHub-source install worked. Hosted Ubuntu CI passed; the initial macOS job was later cancelled without executing steps. Read SUMMARY.md and live workflow results for subsequent verification. Origin uses the already verified twerdster SSH identity; the HTTPS OAuth credential lacks workflow scope. Do not expand account permissions merely to bypass that limitation. Docs-only status commits may use [skip ci] when no code/site behavior changed; site changes must actually deploy and be verified.

## Presentation and status

The official logo is assets/branding/dshare-logo-v1.png. Preserve it; create sibling versions for variants. The web package contains a copy; update that copy deliberately when a logo version changes. Badges are refreshed by tools/update_badges.py and must reflect evidence. The project README uses local assets; the wheel metadata uses the separate PyPI-friendly bindings/python/PYPI.md, which avoids broken relative image URLs. Keep version strings synchronized across root metadata and Python runtime.

## Boundaries

The separate DirtyDataSharing review and its vendor source remain intact. No old benchmark result should be advertised as this library's measured performance. GitHub source and Pages publication are authorized; this does not authorize PyPI publishing or unrelated account changes. Follow the standing machine restriction on prohibited account domains before account-dependent action.
