# DirtyShare context

Project root: the repository containing this file. Created 4 December 2026 to redesign DirtyDataSharing as a small interoperable library. The confirmed name is DirtyShare, with Python distribution/import and CLI command dirtyshare. Native ds_* ABI, libdshare, C++/Rust names and compatible Python dshare import are preserved. Naming observations are in docs/naming.md. This is an original implementation; the historical source was reviewed separately and is not vendored here.

## Direction

The default Python API now implements DS01 TCP using the standard library and works without a native build. A single ROOT pyproject.toml builds the dirtyshare wheel with library, CLI and web assets; bindings/python/pyproject.toml was removed to avoid competing package roots. `import dirtyshare` is primary; `import dshare` remains compatible. NativeChannel/native_connect/native_listen explicitly use the optional C99 library, which retains the four-operation C ABI and C++/Rust wrappers. Both backends support one peer, numeric IPv4 endpoints, bounded messages and monotonic I/O deadlines. Shared memory, typed arrays, MATLAB, Swift, Kotlin, iOS, Android and ESP32 packaging remain roadmap items.

CLI: dirtyshare send/recv/web and python -m dirtyshare (compatible python -m dshare). The web tool is a loopback-only stdlib HTTP gateway with a packaged responsive page; it opens real TCP channels, supports text/hex/base64, downloads received bytes, activity and a true bidirectional TCP echo demo. Host/Origin/token guards, body/message/time limits and per-channel busy rejection protect the local HTTP boundary. This is a local developer tool, not a hosted Site or a browser raw-TCP transport.

The user selected a 🕺-inspired dancing icon as the official logo. Master PNG and generation record are in assets/branding; a packaged copy serves the web UI. Local SVG badges include CLI/web and distinguish available work from planned targets. README.md is the project landing page. A verified browser screenshot is docs/images/console-preview.jpg.

## Current verification

Local verification on macOS 15.1.1 / Apple M3 Max: 16 native core + 8 native binding + 3 native/pure-protocol-example + 16 default Python backend + 7 CLI + 7 web + 4 clean-installed-wheel cases = 61 integration cases. Existing native C++↔Python and Rust↔Python coverage is explicitly pinned to _native after changing defaults; new cases include Python↔C in both directions, real 1 MiB web echo and binary files. A flaky test precondition assumed send meant receiver readiness; select+MSG_PEEK now waits for the necessary bytes before poll assertions, with no production-code change. Original failure evidence is preserved in build/cli-web-initial-failure.json; final commands/evidence in build/cli-web-verification.json and build/package-verification.json.

Browser QA verified actual send/receive against a separate TCP peer, demo, help, desktop layout and 390px phone layout (no horizontal overflow). Preview server was task-owned and is stopped during final teardown; launch dirtyshare web to use the tool. The portable py3-none-any wheel includes UI assets and no native binary. A task-local .venv is installed from that wheel for immediate CLI/web use without global installation. Installed tests run outside the checkout with PYTHONPATH/DSHARE_LIBRARY unset and exercise CLI plus the packaged web server. CMake install/export consumer and Cargo examples previously passed; Cargo has zero separate unit cases.

Do not infer working support from a target appearing in the roadmap or from a configured CI workflow. Linux has a configured CI target but was not locally run; mobile, ESP32, MATLAB and shared memory remain planned. No PyPI package has been published. The user authorized the dedicated GitHub repository and Pages publication. The verified permitted GitHub account is twerdster; the public repository is https://github.com/twerdster/DirtyShare, with Pages configured for GitHub Actions. Initial source push/deployment is pending; no hosted success is claimed yet.

## Project website

Public destination: https://twerdster.github.io/DirtyShare/. Buildless landing-page sources are in site/; tools/build_site.py copies a complete artifact into build/site. The Pages workflow publishes on relevant main pushes or manual dispatch. Five site build/artifact tests passed, with desktop/mobile browser QA for examples, copy controls and the UTF-8 encoder; the 390px layout has no horizontal overflow. Local machine paths and generation execution identifiers were removed from public documentation. See docs/github-pages.md for operations and exact verification boundaries. The website introduces the project and links to the local console; it does not run a hosted TCP gateway.

## Documentation

Read this file, then SKILL.md, then README.md. Detailed CLI/web/naming/protocol/platform/architecture/verification/roadmap and Pages docs are under docs/. Contributor/security/change guidance and issue/PR/CI templates are included. CMake 3.20+ installs the optional native SDK and imported dshare::dshare target. MIT applies to new code; original source is not imported or relicensed. Earlier benchmark numbers do not measure this library. GitHub/Pages publication is authorized; PyPI publishing has not occurred.
