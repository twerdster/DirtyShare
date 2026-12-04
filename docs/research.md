# Simple connections for research code

DirtyShare serves researchers joining a few scripts, native programs or lab devices for an experiment. The intended setting is two known peers on one computer or a trusted lab network. The goal is to get a small connection working, inspect it, and return to the experiment.

## The work it should make easy

- Send a measurement or a bounded batch from acquisition code to an analysis script.
- Exchange results between Python, C, C++ and Rust without changing the transport for each language.
- Replace a disposable test client with the included CLI or local browser console.
- Reproduce a connection from a short example, a documented payload and an explicit endpoint.

MATLAB and bounded-memory ESP32 implementations are the next priority. They remain planned until actual cross-language and hardware runs are recorded. Swift, Android and other platforms follow demonstrated research needs. See the [support matrix](platforms.md).

## Product contract

| Concern | Commitment |
| --- | --- |
| Setup | One Python install for library, CLI and console; no required native build or Python runtime dependencies |
| Basic API | Open, send, receive, close; one peer per channel, with repeated messages on that connection |
| Data | Complete byte messages; no required schema, serialization framework or generated code |
| Inspectability | Plain documented framing, CLI text/hex/base64, local message composer and received-byte downloads |
| Bounds | Configured message caps and operation deadlines; default maximum 1 MiB and default operation timeout five seconds |
| Failure | Report errors; never silently reconnect or replay an uncertain experiment command |
| Interoperability | A small wire specification and verified cross-language cases; intended platforms are labeled separately from tested ones |

Keep the basic path small. Add optional helpers only when they remove repeated work in an actual experiment. A new adapter should include a short runnable pair, installation instructions and recorded interoperability results.

## A useful first trial

Run the [simulated measurement walkthrough](lab-stream.md): one process sends several JSON records, a second checks their sequence and prints them, then acknowledges completion. It uses the existing byte API and Python's standard library. It is an example application protocol, not a built-in telemetry or delivery service.

Start with UTF-8 JSON for small measurements: include a sequence number, a value, units and a clearly defined timestamp. For binary samples, agree on dtype, shape, byte order, array order and version before sending. DS01 frames payloads; it does not infer array metadata or synchronize clocks. Numeric-array helpers remain planned.

## Choose the scope deliberately

DirtyShare's contribution is packaging a simple connection and its inspection tools. Its TCP framing is conventional. It does not claim a novel transport, zero-copy behavior or measured performance superiority.

Use a system designed for discovery and fan-out when many producers and subscribers need to find each other. Use a durable messaging service when offline consumers must recover data. Use an authenticated encrypted transport for untrusted networks. Keep hard real-time loops, interlocks and safety-critical control in a system with the required guarantees.

Applications remain responsible for recording experiment data, interpreting messages, acknowledging processing and deciding whether an operation can safely be retried. A successful send does not prove a measurement was saved or a command executed. The [protocol](protocol.md), [failure semantics](architecture.md) and [security boundary](../SECURITY.md) describe the current behavior.

## What counts as a useful release

1. A researcher can install it, run a working pair, and inspect the same bytes with the CLI or console from the published instructions.
2. Each advertised language pair has a reproducible interoperability run, including disconnects, malformed frames, oversized messages and timeouts.
3. MATLAB and ESP32 support is advertised only after real runtime/device trials, including bounded-memory operation for the ESP32.
4. Practical trials determine the next helper. Automatic replay, a broker, schema generation and broad middleware features do not enter the core by default.

The [roadmap](roadmap.md) orders this work. The [verification record](verification.md) describes completed checks; this specification does not itself establish new support.
