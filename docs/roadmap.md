# Roadmap

This is an experimental v0.1 effort. The list records intended work, not release dates or existing platform support.

## Qualify the initial TCP implementation

- [ ] Run and record hosted Linux and macOS CI.
- [ ] Exercise native and pure-Python disconnect, timeout and malformed-peer cases across operating systems.
- [ ] Publish reproducible latency, throughput and CPU measurements with payload sizes and correctness checks.
- [ ] Review ABI and wire compatibility before the first tagged release.
- [ ] Publish build/install artifacts with provenance and a clear version policy.

## Make adoption easier

- [ ] Add typed array helpers with explicit dtype, shape, byte order and array order; test conversion across languages.
- [ ] Add a MATLAB MEX adapter and an actual MATLAB round trip.
- [ ] Publish the Python distribution after clean-wheel validation; publish Rust bindings with explicit native-library setup.
- [ ] Validate Python and its CLI on Windows; native Windows support remains a separate task.
- [ ] Test browser interactions in multiple browsers and improve accessibility with observed user feedback.
- [ ] Add Swift and Android JNI examples, then run them on devices.
- [ ] Add a bounded-memory ESP-IDF TCP example and test on an ESP32.
- [ ] Implement and test Windows sockets.

## Evaluate only against a concrete need

- [ ] Persistent shared-memory channels with explicit ownership and recovery semantics.
- [ ] Optional zero-copy acquire/commit/release API.
- [ ] IPv6 and hostname resolution.
- [ ] Secure transport or integration guidance for an authenticated encrypted channel.
- [ ] Multi-peer services or asynchronous polling without changing simple channel semantics.

Changes should keep the basic byte-message API small. A new transport must document its actual platform constraints and preserve or explicitly expose differences in ownership and failure behavior. Avoid adding discovery, schema tooling or a broker until a demonstrated use case justifies the dependency.
