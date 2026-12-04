# Roadmap

DirtyShare focuses on small research setups: a few scripts, native programs and lab devices exchanging measurements or experiment commands between known peers. The priority is getting that connection working with little setup and making its messages easy to inspect. This is an experimental v0.1 effort; the list records intended work, not release dates or existing platform support.

## First usable research release

- [ ] Provide a reproducible lab walkthrough: a native acquisition program sends a measurement to Python, and the CLI or local console inspects the same message. Include installation, both terminals, expected output and disconnect handling.
- [ ] Publish the Python distribution after clean-wheel validation, with the library, CLI and local console in the same install.
- [ ] Review ABI and wire compatibility before the first tagged release; publish a clear version policy and build/install provenance.
- [ ] Record hosted Linux and macOS CI evidence and its limits in the verification documentation.
- [ ] Maintain cross-language conformance checks for framing, empty messages, message bounds, deadlines and disconnects. These contracts already exist; qualification must preserve them.
- [ ] Exercise native and pure-Python disconnect, timeout and malformed-peer cases across operating systems.
- [ ] Publish reproducible latency, throughput and CPU measurements with payload sizes and correctness checks.

## Connect the next lab tools

- [ ] Add a MATLAB MEX adapter and an actual MATLAB round trip.
- [ ] Add a bounded-memory ESP-IDF TCP example, document its buffer/heap budget and deadlines, and test on an ESP32 against a desktop peer.
- [ ] Consider an optional, narrow numeric-array envelope with explicit dtype, shape, byte order and array order. Validate conversion across the languages that use it; keep raw byte messages and the core API independent of it.
- [ ] Improve setup diagnostics and examples from observed lab workflows; preserve the ability to inspect messages through the CLI and local console.
- [ ] Document deliberate reconnect and application acknowledgements without silently replaying experiment commands whose delivery is uncertain.

MATLAB and ESP32 remain planned until their implementations and actual round trips are verified. The purpose of these adapters is a small working connection, not a general instrument-control framework.

## Broaden support when a workflow needs it

- [ ] Validate Python and its CLI on Windows; native Windows support remains a separate task.
- [ ] Implement and test Windows sockets when a native consumer needs them.
- [ ] Publish Rust bindings with explicit native-library setup.
- [ ] Test browser interactions in multiple browsers and improve accessibility with observed user feedback.
- [ ] Add Swift and Android JNI examples in response to a concrete experiment workflow, then validate packaging, lifecycle and actual device round trips.

## Evaluate only against a concrete need

- [ ] Persistent shared-memory channels with explicit ownership and recovery semantics.
- [ ] Optional zero-copy acquire/commit/release API.
- [ ] IPv6 and hostname resolution.
- [ ] Secure transport or integration guidance for an authenticated encrypted channel.
- [ ] Multi-peer services or asynchronous polling without changing simple channel semantics.

Changes should keep the basic byte-message API small. A new transport must document its actual platform constraints and preserve or explicitly expose differences in ownership and failure behavior. The default workflow should not require a broker, schema generator or background service. Discovery and broader distributed-messaging features are outside the current focus. DirtyShare does not provide hard real-time scheduling or a safety-critical control system.
