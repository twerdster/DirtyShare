# Simple connections for research code

DirtyShare serves researchers joining a few scripts, native programs or lab devices for an experiment. The intended setting is two known peers on one computer or a trusted lab network. The goal is to get a small connection working, inspect it, and return to the experiment.

## The work it should make easy

- Send a measurement or a bounded batch from acquisition code to an analysis script.
- Exchange results between Python, C, C++ and Rust without changing the transport for each language.
- Let same-user local acquisition and analysis programs share a named byte buffer, taking checked snapshots without socket framing.
- Replace a disposable test client with the included CLI or local browser console.
- Reproduce a connection from a short example, a documented payload and an explicit endpoint.

The MATLAB shared-buffer reader is MEX source only: it has not been built or run in MATLAB. That validation and a bounded-memory ESP32 implementation remain priorities. Swift, Android and other platforms follow demonstrated research needs. See the [support matrix](platforms.md).

## Product contract

| Concern | Commitment |
| --- | --- |
| Setup | One Python install for library, CLI and console; no required native build or Python runtime dependencies |
| TCP API | Open, send, receive, close; one peer per channel, with repeated messages on that connection |
| Local shared API | Create/open, read/write byte ranges, close and explicit unlink; fixed-size current state on same-user macOS/Linux |
| Data | Byte messages or shared byte ranges; no required schema, serialization framework or generated code |
| Inspectability | Documented TCP framing and shared-memory format; CLI text/hex/base64 and local console inspect TCP messages |
| Bounds | TCP message caps and I/O deadlines; shared-buffer range checks and lock-wait timeouts. Default message/buffer size is 1 MiB and timeout is five seconds |
| Failure | Report errors; never silently reconnect or replay an uncertain experiment command |
| Interoperability | A small wire specification and verified cross-language cases; intended platforms are labeled separately from tested ones |

Keep the basic path small. Add optional helpers only when they remove repeated work in an actual experiment. A new adapter should include a short runnable pair, installation instructions and recorded interoperability results.

## A useful first trial

Run the [simulated measurement walkthrough](lab-stream.md): one process sends several JSON records, a second checks their sequence and prints them, then acknowledges completion. It uses the existing byte API and Python's standard library. It is an example application protocol, not a built-in telemetry or delivery service.

Start with UTF-8 JSON for small measurements: include a sequence number, a value, units and a clearly defined timestamp. For binary samples, agree on dtype, shape, byte order, array order and version before sending. DS01 frames payloads; it does not infer array metadata or synchronize clocks. Numeric-array helpers remain planned.

For local snapshots, use the [shared-buffer walkthrough](shared-memory.md). The creator owns explicit unlink after peers finish; closing a handle leaves the object available. Each operation copies a range under a lock, and `read_into` can reuse a destination. Repeated reads may return unchanged data and intermediate writes may be missed. There is no queue or notification. Multiple calls are not a transaction, and a process dying mid-write can leave partial state. Its timeout bounds lock contention, not total call duration.

## Choose the scope deliberately

DirtyShare's contribution is packaging a simple research connection, its inspection tools and a small interoperable shared-range API. Its TCP framing and shared-memory mechanisms are conventional. It does not claim a novel transport, zero-copy behavior or performance superiority.

Use a system designed for discovery and fan-out when many producers and subscribers need to find each other. Use a durable messaging service when offline consumers must recover data. Use an authenticated encrypted transport for untrusted networks. Keep hard real-time loops, interlocks and safety-critical control in a system with the required guarantees.

Applications remain responsible for recording experiment data, interpreting messages, acknowledging processing and deciding whether an operation can safely be retried. A successful send does not prove a measurement was saved or a command executed. The [protocol](protocol.md), [failure semantics](architecture.md) and [security boundary](../SECURITY.md) describe the current behavior.

## What counts as a useful release

1. A researcher can install it, run a working pair, and inspect the same bytes with the CLI or console from the published instructions.
2. Each advertised language pair has a reproducible interoperability run: TCP checks include disconnects, malformed frames, oversized messages and timeouts; shared-buffer checks include bounds, lifecycle, locking and incompatible metadata.
3. MATLAB and ESP32 support is advertised only after real runtime/device trials, including bounded-memory operation for the ESP32.
4. Practical trials determine the next helper. Automatic replay, a broker, schema generation and broad middleware features do not enter the core by default.

The [roadmap](roadmap.md) orders this work. The [verification record](verification.md) describes completed checks; this specification does not itself establish new support.
