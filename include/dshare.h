/* SPDX-License-Identifier: MIT */
#ifndef DSHARE_H
#define DSHARE_H

#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

typedef struct ds_channel ds_channel;

enum { DS_CONNECT = 0, DS_LISTEN = 1 };
enum {
    DS_OK = 0,
    DS_TIMEOUT = -1,
    DS_BUFFER_SMALL = -2,
    DS_TOO_LARGE = -3,
    DS_CLOSED = -4,
    DS_INVALID = -5,
    DS_IO = -6,
    DS_UNSUPPORTED = -7,
    DS_PROTOCOL = -8,
    DS_NOMEM = -9
};

/* v0.1.0 development API. Numeric IPv4 tcp://IP:port only; one peer per
 * channel, one caller at a time. max_message_bytes must be positive.
 * DS_LISTEN accepts one connection then closes its listening socket.
 * timeout_ms: -1 waits forever, 0 polls, >0 is a whole-operation monotonic
 * deadline. No reconnects or automatic message retries. *out is cleared on
 * failure. No authentication or encryption is provided by this transport. */
int32_t ds_open(const char *endpoint, uint32_t role,
                uint32_t max_message_bytes, int32_t timeout_ms,
                ds_channel **out);

/* Frame: ASCII DS01, uint32 little-endian size, then size bytes. Empty
 * messages are supported. DS_OK means data has been accepted locally and
 * the caller may reuse its buffer; it is not a delivery acknowledgement.
 * An oversized send is rejected without closing the channel. */
int32_t ds_send(ds_channel *channel, const void *data, uint32_t size,
                int32_t timeout_ms);

/* received_or_required is required and is set to 0 initially. On success
 * it reports received bytes. DS_BUFFER_SMALL reports required bytes and
 * retains the frame for the next ds_recv; its payload is not discarded.
 * NULL data is valid with capacity 0. Oversized incoming frames return
 * DS_TOO_LARGE and invalidate the channel. Malformed framing returns
 * DS_PROTOCOL and invalidates it. EOF returns DS_CLOSED.
 * An idle timeout is retryable. A timeout after ANY frame bytes have been
 * transferred (including a header retained by DS_BUFFER_SMALL) returns
 * DS_CLOSED and invalidates the channel. Other socket failures return
 * DS_IO and invalidate it. After invalidation call ds_close to free it. */
int32_t ds_recv(ds_channel *channel, void *data, uint32_t capacity,
                uint32_t *received_or_required, int32_t timeout_ms);

/* NULL is allowed. Reusing a pointer after ds_close is invalid. */
void ds_close(ds_channel *channel);

#ifdef __cplusplus
}
#endif
#endif
