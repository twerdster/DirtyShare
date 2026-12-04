# Command line

The command-line tool is included in the same Python distribution as the library and browser tool. There is no separate CLI package or required native build. The confirmed command name is `dirtyshare`; no package has been published to PyPI.

Install from this checkout:

```sh
python3 -m pip install .
dirtyshare --help
```

The commands below use numeric IPv4 TCP endpoints and DS01 messages. Start a receiver in one terminal:

```sh
dirtyshare recv tcp://127.0.0.1:9000 --timeout-ms -1
```

Send from another:

```sh
dirtyshare send tcp://127.0.0.1:9000 "hello from DirtyShare"
```

`recv` listens by default; `send` connects by default. A listener accepts one peer. Use `send --listen` with `recv --connect` to reverse those roles. For another device, listen on `0.0.0.0` and connect to its actual LAN IPv4 address. The TCP protocol has no authentication or encryption; see [security](../SECURITY.md).

## Send bytes

Choose one payload source: a positional message, `--file PATH`, or `--stdin`. Files are sent as raw bytes; `--file` cannot be combined with hex/base64 encoding. `--encoding utf8|hex|base64` controls how textual input or standard input becomes payload bytes.

```sh
dirtyshare send tcp://127.0.0.1:9000 --file sample.bin
dirtyshare send tcp://127.0.0.1:9000 "00ff10" --encoding hex
```

Each invocation sends one message and closes its channel. Send success means the source buffer can be reused, not that the remote application processed the message.

### Closing after one send

`send` does not read messages. If the peer sends something first (for example a command) and the sender simply closed, the operating system could reset the connection because of that unread data, and a reset can discard the sent message before the peer reads it. Practical trials hit this: the CLI exited 0 while the peer got "connection reset".

So after a successful send, the CLI half-closes (the peer sees end-of-stream after the message), discards anything the peer sends, and waits for the peer to close, bounded by `--close-wait-ms` (default 1000):

- The peer closes within the bound: exit 0. Discarded inbound bytes are noted on standard error.
- The bound expires (peer stays open, or keeps sending): the CLI closes anyway, prints a warning and still exits 0. If the peer sends more after that, a reset is still possible.
- The connection fails during this wait, for example a reset because the peer closed without reading: exit 1, stating the message was sent but may not have been read.
- `0` does not wait. After half-closing it makes at most one nonblocking read (up to 64 KiB) of bytes already queued; more queued data can remain, so a reset is still possible. `-1` waits until the peer closes, however long that takes.

A clean close only means the peer closed its end. It does not prove the peer application read, stored or processed the message. When that matters, have the peer reply with an application acknowledgement and use the library, which can both send and receive. Library `close()` is unchanged and closes immediately.

## Receive bytes

`--format text` is the standard-output default. Other standard-output formats are `raw`, `hex`, `base64` and `json`. `--output PATH` always writes the exact received bytes, independently of `--format`:

```sh
dirtyshare recv tcp://127.0.0.1:9000 --output received.bin --timeout-ms -1
```

`--count N` receives N messages from the same accepted connection; it does not accept N independent sender connections. The default count is one. A persistent library sender can send several messages on that connection.

Text, hex, base64 and JSON standard outputs end each message with a newline. Raw output adds nothing; receiving several raw messages or writing several messages to one output file concatenates their bytes. `--output` opens and overwrites its destination only after the first complete message arrives. A connection failure or failed first receive leaves an existing file intact.

## Bounds and timeouts

Both commands accept `--max-message-bytes` (default 1 MiB) and `--timeout-ms` (default 5000). A value of `-1` waits indefinitely; `0` polls; a positive value limits each channel operation. It is not a guaranteed whole-process deadline, particularly when receiving multiple messages or reading a local input source. `send` can additionally spend up to `--close-wait-ms` waiting for the peer to close (see above).

Messages above the configured bound are rejected. An idle timeout is retryable at the library level; partial-frame failures close the connection and are not automatically replayed. The [protocol](protocol.md) and [architecture](architecture.md) explain these semantics.

Exit status is 0 for success, 1 for an operation/data error, 2 for argument usage errors and 130 for Ctrl+C. The installed command's `--help` output is the authority for flags. The module entry points are `python3 -m dirtyshare` and compatibility `python3 -m dshare`; package naming and native-interface compatibility are recorded in [naming](naming.md).
