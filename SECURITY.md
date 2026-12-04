# Security

This is experimental software without a security audit or a supported-release policy.

The initial TCP transport provides no authentication, encryption or peer identity. Its payload limit bounds a single message; it is not a complete resource-abuse defense. Choose a sensible limit and bind only to the interface intended for your application. Applications requiring authenticated confidential communication need an appropriate secure transport or tunnel.

## Named shared buffers

Shared buffers are for cooperating processes running as the same user on one macOS/Linux host. Objects and stable lock sidecars use private owner permissions; names are validated, creation never replaces an existing object, and cooperating copies use file locks. These checks do not isolate data from other software running as that user. A process dying during a write can leave partial bytes. Multiple calls are not a transaction; applications own readiness signalling, validation and recovery. See the [shared-buffer contract](docs/shared-memory-format.md).

## Local browser bridge

The browser tool starts a local HTTP server and uses Python to open real DS01 TCP channels. It must bind only to `127.0.0.1` or `localhost`. Its HTTP boundary checks the Host header, rejects a supplied foreign Origin, sets no cross-origin access permission and requires a process-local token in `X-DirtyShare-Token` for POST operations. The token is delivered in the page to the local browser; it is not a multi-user login or authentication for the remote TCP peer.

HTTP request bodies, message sizes and operation timeouts are bounded. A per-channel busy guard rejects overlapping operations instead of queuing unbounded lock waits. These guards reduce exposure to other websites and unintended network clients; they do not isolate the tool from software already running as the same local user. Keep it local rather than exposing it through a public bind, tunnel or reverse proxy. Close channels and stop the bridge when finished. See [web tool details](docs/web.md) for exact limits and behavior.

## Reporting

Report suspected vulnerabilities privately to the repository maintainer. A dedicated private reporting channel is not configured yet. Do not put exploit details, credentials, private payloads or other secrets in a public issue; ask the maintainer for a private contact route first.

Useful reports identify the affected revision, platform, minimal reproduction, observed impact and any suggested fix. Do not test against services or devices you do not own or have permission to assess.
