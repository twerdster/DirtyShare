# Changelog

## Unreleased

Initial v0.1 development scope; no tagged release or compatibility guarantee yet.

- Confirmed DirtyShare as the project name and `dirtyshare` as the Python distribution/import and CLI command.
- Focused the project on small research connections, with an explicit scope, a simulated measurement stream and a roadmap prioritizing MATLAB and ESP32 validation.

- Original C99 library with a small C ABI for one-peer byte-message channels.
- POSIX numeric-IPv4 TCP backend, bounded DS01 framing and operation deadlines.
- Explicit buffer ownership, receive-capacity reporting and connection invalidation after partial-frame failure.
- C++11 and Rust adapters, explicit Python native calls, and sender/receiver examples.
- Default standard-library Python backend with no required native binary; existing `dshare` imports remain compatible alongside `dirtyshare`.
- One local-install Python distribution with `dirtyshare send`, `recv` and `web` commands; no separate CLI/web extras or runtime dependencies.
- Local browser page and HTTP bridge with real DS01 TCP transfers, loopback binding, Host/Origin checks, process-local POST token and request/operation limits.
- Numeric loopback web startup without reverse DNS, plus a real-echo regression and installed-startup failure diagnostics.
- Standalone standard-library Python protocol client and integration tests.
- Installable CMake package with the `dshare::dshare` imported target.
- Protocol, architecture, platform and contribution documentation; Linux/macOS CI configuration.
- Public-registry naming observations and source/wheel installation guidance; PyPI publication remains pending.
- Published the dedicated GitHub repository and Pages project website, with five static-site checks and verified public rendering. Hosted Ubuntu CI passed; PyPI publication remains pending.

- Python errors explain common setup mistakes without changing statuses: expected endpoint form, OS connect/listen error (also chained as `__cause__`), sizes versus `max_message_bytes`, and only the four bytes received in place of the `DS01` magic. A keyword-only `Error.detail` holds this text. CLI `--timeout-ms` help now describes a per-operation bound, not a whole-process deadline.

Validation results belong in the project summary. Planned shared memory, Windows, ESP32, Android, iPhone and MATLAB work is listed in [the roadmap](docs/roadmap.md), not claimed as delivered here.
