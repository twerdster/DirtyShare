# Local browser tool

The browser tool is included in the same Python package as the API and CLI. It serves a local page and bridges its HTTP requests to real DS01 TCP channels using the pure-Python backend. Browsers do not open raw TCP sockets themselves. No C library, account or separate web package is required.

Install from the repository root, then start the bridge:

```sh
python3 -m pip install .
dirtyshare web
```

The default address is `http://127.0.0.1:8765/`; the command prints its address and opens a browser. Use `--no-browser` to open the printed URL yourself, or `--port 8766` to choose another port. Only `--host 127.0.0.1` and `--host localhost` are accepted. Stop with Ctrl+C when finished.

## Try a transfer

The page's demo creates a real loopback TCP pair, sends the supplied UTF-8 payload with DS01 framing, echoes it back over TCP and verifies both directions. Its displayed duration includes local setup and application work. It is a diagnostic, not a reproducible throughput or latency benchmark.

To use an external peer, first start a CLI receiver:

```sh
dirtyshare recv tcp://127.0.0.1:9000 --timeout-ms -1
```

In the page, open `tcp://127.0.0.1:9000` as a **connect** channel and send a message. The terminal receives it. Conversely, a page **listen** operation waits for a TCP peer; connect promptly from a CLI or library sender. Listening accepts one peer, rather than creating a reusable multi-client server.

Channels belong to the bridge process and are shared by its local tabs. They last until closed or the bridge stops. An overlapping operation or close request on the same channel receives HTTP 409 (busy); it does not queue behind the active operation. Server shutdown closes remaining channels after bounded active operations finish. Restarting the bridge clears channels and changes its process-local HTTP token.

## HTTP interface

The page receives its token in the `dirtyshare-token` meta element. POST requests need `Content-Type: application/json` and `X-DirtyShare-Token` with that value. Host must match the local bridge address. A supplied Origin must match an allowed local HTTP origin. There is no CORS permission for other sites.

| Route | Request | Successful response |
| --- | --- | --- |
| `GET /api/status` | None | Version, `backend: "python"`, channel metadata and limits |
| `POST /api/channel/open` | `endpoint`, `role` (`connect` or `listen`); optional `max_message_bytes`, `timeout_ms` | `channel` with `id`, `endpoint`, `role` |
| `POST /api/channel/send` | `channel_id`, `data` string; optional `encoding` (`utf8`, `hex`, `base64`), `timeout_ms` | Byte count and `duration_ms` |
| `POST /api/channel/recv` | `channel_id`; optional `timeout_ms` | Byte count, `data_base64`, optional valid UTF-8 `text`, `duration_ms` |
| `POST /api/channel/close` | `channel_id` | `closed: true` |
| `POST /api/demo` | `data` UTF-8 string | Verified sent/received counts, base64/text and duration |

Errors are JSON objects shaped as `{"error":{"message":"...","status":-1}}`; a native-style status is included only for channel errors. Failed operations do not automatically reconnect or replay messages. The [protocol](protocol.md) describes partial-frame failure behavior.

The server also serves its packaged page, stylesheet, script and logo. It serves files from the packaged static directory, not arbitrary files from the current working directory.

## Limits and boundary

- Up to 16 stored channels per bridge process.
- Up to 1 MiB per payload and 2 MiB per encoded JSON request body. JSON/encoding overhead counts toward the body bound, so a full 1 MiB hex payload cannot fit in one 2 MiB JSON request.
- Operation timeouts from 0 to 5000 ms, default 5000; indefinite HTTP channel operations are not offered. Python lock waiting and conversion are outside the I/O timeout.
- Numeric IPv4 TCP endpoints only. The bridge itself is loopback-only, but a channel may connect to an explicitly entered remote IPv4 peer.

Loopback binding, Host/Origin checks and the token protect the local HTTP boundary. They do not authenticate or encrypt the DS01 TCP connection, isolate tabs from each other or provide a multi-user service. Keep the bridge local. See [security](../SECURITY.md) and [platform status](platforms.md).
