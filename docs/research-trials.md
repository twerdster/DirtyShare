# Practical research-user trials

Three Claude Code rounds tested the research scope using actual processes, fresh installations and simulated data. They supplied no project authorship or endorsement context. These are software trials by a model, not interviews with researchers, hardware validation or performance benchmarks.

## Workflows actually run

| Workflow | Observed result |
| --- | --- |
| C++ simulated accelerometer → Python/NumPy analysis | 10,000 three-axis samples in 40 batches; sequence and timing metadata checked; expected RMS and 12 Hz signal peak recovered; JSON completion reply |
| Python camera acquisition ↔ Python controller | Eight 512×512 uint16 images; beam centroid error at most 0.051 pixels against simulation ground truth |
| Larger camera frames | 1024×1024 images worked after both peers raised their message limits |
| CLI as a test peer | Inspected binary headers as hex and replayed a recorded camera frame from a file |
| Local console gateway as a test peer | Sent commands and binary frames through its HTTP API; missing-token request rejected. Claude did not test the browser page itself |

The trial also interrupted peers, restarted them, used mismatched counts, connected extra clients, sent non-DS01 data and exceeded frame limits. Its own initial harness mistakes were identified separately from library behavior.

## Feedback and changes

Claude judged the tool useful for a small lab prototype: known peers, bounded messages, explicit encoding and application acknowledgements where completion matters. The most useful pieces were the simple frame format, cross-language connection, CLI and local inspection gateway. Opaque errors and one-shot teardown behavior got in the way.

- [Draft PR #1: one-shot CLI teardown](https://github.com/twerdster/DirtyShare/pull/1) follows a message-loss reproduction with a bounded half-close/drain attempt. An independent review led to an interrupted-read deadline regression, bounded test-readiness waits, portable payloads and coverage for `send --listen`.
- [Draft PR #2: actionable setup errors](https://github.com/twerdster/DirtyShare/pull/2) preserves status codes and error compatibility while adding OS causes, expected endpoint form, size/limit values and bounded framing-header diagnostics.

Both remain unmerged. A bounded drain reduces reset risk; expiry, poll mode or later peer traffic can still cause a reset. It is not a receipt or processing acknowledgement. Library `close()` and the C ABI remain unchanged by PR #1.

## Acceptance evidence

The final round built wheels from clean source exports and installed them outside the checkout with source/native-path overrides removed. PR #1 passed seven installed-user probes, including recorded binary replay after an inbound request, late readers, finite/poll/explicit infinite close waits and peer reset. PR #2 preserved statuses and CLI exits while improving absent-listener, invalid-endpoint, oversized-frame and malformed-header errors. Positional `Error(status, required)` and retained undersized receives remained compatible.

A separate uncommitted combination of both PRs passed **57 cases once**: 25 Python backend (zero skips, reusing the unchanged native library), 20 CLI, eight web and four fresh installed-wheel cases. Production files merged automatically. Overlapping appended tests and documentation required reconciliation with both sides retained; whichever PR merges second needs that reconciliation. Native core, C++ and Rust suites were not rerun for this combined check. Each PR's runtime head also has hosted macOS and Ubuntu CI evidence; live draft checks may include duplicate queued runs.

MATLAB, ESP32, mobile packaging, typed-array helpers, discovery and shared memory remain planned. The trials establish working examples and concrete failure behavior on desktop software, not general platform support or a claim that other messaging libraries are inferior.
