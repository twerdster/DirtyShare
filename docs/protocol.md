# DS01 protocol draft

Status: v0.1 development draft. No published compatibility promise yet.

TCP is a byte stream. Each dshare message has exactly this frame:

| Offset | Bytes | Meaning |
| --- | --- | --- |
| 0 | 4 | ASCII `DS01` (`44 53 30 31` in hexadecimal) |
| 4 | 4 | Unsigned 32-bit payload length, little-endian |
| 8 | length | Opaque payload bytes |

Example: the three-byte payload `abc` is `44 53 30 31 03 00 00 00 61 62 63`.

Empty messages have length zero and contain only the eight-byte header. Frames can be adjacent, fragmented across reads, or coalesced into one socket read. Receivers must not treat a TCP read boundary as a message boundary. Payload bytes may contain arbitrary values, including zeros or the magic sequence.

## Limits and errors

Each channel has a positive `max_message_bytes` fixed at open time. The protocol's length field can represent up to `UINT32_MAX`, but applications should choose a much smaller bound appropriate to their memory and workload. The two peers do not negotiate their limits.

- A local send above the configured maximum returns `DS_TOO_LARGE` without closing the channel.
- An incoming length above the receiver's maximum returns `DS_TOO_LARGE` and invalidates the connection before accepting its payload.
- Wrong magic returns `DS_PROTOCOL` and invalidates the connection. There is no scanning for a later magic sequence.
- An insufficient destination returns `DS_BUFFER_SMALL`, reports the required length and retains the frame for another receive call.
- EOF returns `DS_CLOSED`. Socket failure invalidates the channel.
- Timeout before any frame bytes transfer is retryable. Timeout after partial progress, including a retained header, invalidates the connection and returns `DS_CLOSED`.

The exact call contract, including argument validation, is in [dshare.h](../include/dshare.h).

## Application contract

DS01 supplies message boundaries and bounded lengths. It does not supply a payload schema, checksums, compression, authentication, encryption, peer identity, delivery acknowledgements or reconnection. TCP ordering does not mean that a remote application processed a message.

Define an application payload separately. For example, encode a schema version, explicit little-endian numeric fields and dimensions before array data. Never use a pointer or a compiler's native struct layout as a cross-platform wire format.

Future incompatible framing needs a different protocol identifier or explicit negotiation. Changing this draft requires updating this document, protocol tests and the changelog together.
