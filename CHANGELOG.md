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

- `dirtyshare send` makes a bounded attempt to drain unread inbound data: it half-closes, discards peer bytes and waits up to `--close-wait-ms` (default 1000) for the peer to close. This reduces the risk of a connection reset discarding an already-sent message when the peer had sent first; unread bytes or new peer traffic at expiry can still cause a reset. A reset during this wait now exits 1 instead of 0. `--close-wait-ms 0` makes at most one nonblocking 64 KiB read and does not drain everything. A finite bound is absolute: interrupted reads cannot extend it. This is not delivery confirmation; library `close()` is unchanged.

Validation results belong in the project summary. Planned shared memory, Windows, ESP32, Android, iPhone and MATLAB work is listed in [the roadmap](docs/roadmap.md), not claimed as delivered here.
