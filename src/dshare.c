/* SPDX-License-Identifier: MIT */
#define _POSIX_C_SOURCE 200809L
#include "dshare.h"

#include <arpa/inet.h>
#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <netinet/in.h>
#include <netinet/tcp.h>
#include <stdlib.h>
#include <string.h>
#include <sys/select.h>
#include <sys/socket.h>
#include <time.h>
#include <unistd.h>

struct ds_channel {
    int fd;
    uint32_t max_message_bytes;
    uint32_t pending_size;
    int pending;
};

typedef struct {
    int32_t timeout_ms;
    int64_t expires_ns;
} ds_deadline;

static int64_t now_ns(void) {
    struct timespec ts;
    if (clock_gettime(CLOCK_MONOTONIC, &ts) != 0) return -1;
    return (int64_t)ts.tv_sec * INT64_C(1000000000) + ts.tv_nsec;
}

static int32_t make_deadline(int32_t timeout_ms, ds_deadline *deadline) {
    int64_t now;
    if (timeout_ms < -1) return DS_INVALID;
    deadline->timeout_ms = timeout_ms;
    deadline->expires_ns = 0;
    if (timeout_ms > 0) {
        now = now_ns();
        if (now < 0) return DS_IO;
        deadline->expires_ns = now + (int64_t)timeout_ms * INT64_C(1000000);
    }
    return DS_OK;
}

static int32_t wait_ready(int fd, int writing, const ds_deadline *deadline) {
    for (;;) {
        fd_set set;
        struct timeval tv, *tvp = NULL;
        int rc;
        if (fd < 0 || fd >= FD_SETSIZE) return DS_IO;
        FD_ZERO(&set);
        FD_SET(fd, &set);
        if (deadline->timeout_ms >= 0) {
            int64_t remaining = 0;
            if (deadline->timeout_ms > 0) {
                int64_t now = now_ns();
                if (now < 0) return DS_IO;
                remaining = deadline->expires_ns - now;
                if (remaining <= 0) return DS_TIMEOUT;
            }
            tv.tv_sec = (time_t)(remaining / INT64_C(1000000000));
            tv.tv_usec = (suseconds_t)((remaining % INT64_C(1000000000)) / 1000);
            tvp = &tv;
        }
        rc = select(fd + 1, writing ? NULL : &set, writing ? &set : NULL, NULL, tvp);
        if (rc > 0) return DS_OK;
        if (rc == 0) return DS_TIMEOUT;
        if (errno != EINTR) return DS_IO;
    }
}

static int32_t prepare_socket(int fd) {
    int flags = fcntl(fd, F_GETFL, 0);
    int descriptor_flags = fcntl(fd, F_GETFD, 0);
    if (flags < 0 || descriptor_flags < 0 ||
        fcntl(fd, F_SETFL, flags | O_NONBLOCK) < 0 ||
        fcntl(fd, F_SETFD, descriptor_flags | FD_CLOEXEC) < 0) return DS_IO;
    {
        int one = 1;
        if (setsockopt(fd, IPPROTO_TCP, TCP_NODELAY, &one, sizeof(one)) != 0) return DS_IO;
    }
#ifdef SO_NOSIGPIPE
    {
        int one = 1;
        if (setsockopt(fd, SOL_SOCKET, SO_NOSIGPIPE, &one, sizeof(one)) != 0) return DS_IO;
    }
#endif
    return DS_OK;
}

static int32_t invalidate(ds_channel *channel, int32_t status) {
    if (channel->fd >= 0) close(channel->fd);
    channel->fd = -1;
    channel->pending = 0;
    return status;
}

static int32_t parse_endpoint(const char *endpoint, struct sockaddr_in *address) {
    const char *colon, *p;
    char ip[INET_ADDRSTRLEN];
    size_t ip_size;
    unsigned long port = 0;
    if (endpoint == NULL) return DS_INVALID;
    if (strncmp(endpoint, "tcp://", 6) != 0) return DS_UNSUPPORTED;
    p = endpoint + 6;
    colon = strchr(p, ':');
    if (colon == NULL) return DS_INVALID;
    ip_size = (size_t)(colon - p);
    if (ip_size == 0 || ip_size >= sizeof(ip)) return DS_UNSUPPORTED;
    memcpy(ip, p, ip_size);
    ip[ip_size] = '\0';
    memset(address, 0, sizeof(*address));
    address->sin_family = AF_INET;
    if (inet_pton(AF_INET, ip, &address->sin_addr) != 1) return DS_UNSUPPORTED;
    p = colon + 1;
    if (*p == '\0') return DS_INVALID;
    for (; *p != '\0'; ++p) {
        if (*p < '0' || *p > '9') return DS_INVALID;
        port = port * 10 + (unsigned long)(*p - '0');
        if (port > 65535) return DS_INVALID;
    }
    if (port == 0) return DS_INVALID;
    address->sin_port = htons((uint16_t)port);
    return DS_OK;
}

int32_t ds_open(const char *endpoint, uint32_t role, uint32_t max_message_bytes,
                int32_t timeout_ms, ds_channel **out) {
    struct sockaddr_in address;
    ds_deadline deadline;
    ds_channel *channel = NULL;
    int fd = -1, accepted = -1;
    int32_t status;
    if (out == NULL) return DS_INVALID;
    *out = NULL;
    if ((role != DS_CONNECT && role != DS_LISTEN) || max_message_bytes == 0) return DS_INVALID;
    status = make_deadline(timeout_ms, &deadline);
    if (status != DS_OK) return status;
    status = parse_endpoint(endpoint, &address);
    if (status != DS_OK) return status;
    channel = (ds_channel *)calloc(1, sizeof(*channel));
    if (channel == NULL) return DS_NOMEM;
    fd = socket(AF_INET, SOCK_STREAM, 0);
    if (fd < 0) { status = DS_IO; goto fail; }
    status = prepare_socket(fd);
    if (status != DS_OK) goto fail;
    if (role == DS_CONNECT) {
        if (connect(fd, (struct sockaddr *)&address, sizeof(address)) != 0) {
            int error;
            socklen_t size = sizeof(error);
            if (errno != EINPROGRESS && errno != EALREADY && errno != EWOULDBLOCK && errno != EINTR) {
                status = DS_IO; goto fail;
            }
            status = wait_ready(fd, 1, &deadline);
            if (status != DS_OK) goto fail;
            if (getsockopt(fd, SOL_SOCKET, SO_ERROR, &error, &size) != 0 || error != 0) {
                status = DS_IO; goto fail;
            }
        }
    } else {
        int one = 1;
        if (setsockopt(fd, SOL_SOCKET, SO_REUSEADDR, &one, sizeof(one)) != 0 ||
            bind(fd, (struct sockaddr *)&address, sizeof(address)) != 0 || listen(fd, 1) != 0) {
            status = DS_IO; goto fail;
        }
        for (;;) {
            if (deadline.timeout_ms > 0) {
                int64_t now = now_ns();
                if (now < 0) { status = DS_IO; goto fail; }
                if (now >= deadline.expires_ns) { status = DS_TIMEOUT; goto fail; }
            }
            accepted = accept(fd, NULL, NULL);
            if (accepted >= 0) break;
            if (errno == EINTR) continue;
            if (errno != EAGAIN && errno != EWOULDBLOCK) { status = DS_IO; goto fail; }
            status = wait_ready(fd, 0, &deadline);
            if (status != DS_OK) goto fail;
        }
        close(fd);
        fd = accepted;
        status = prepare_socket(fd);
        if (status != DS_OK) goto fail;
    }
    channel->fd = fd;
    channel->max_message_bytes = max_message_bytes;
    *out = channel;
    return DS_OK;
fail:
    if (fd >= 0) close(fd);
    free(channel);
    return status;
}

/* transferred is cumulative across header and payload and survives a
 * retained BUFFER_SMALL header. This makes partial timeout fatal. */
static int32_t transfer(ds_channel *channel, void *buffer, uint32_t size,
                        int writing, const ds_deadline *deadline,
                        uint64_t *transferred) {
    uint32_t offset = 0;
    while (offset < size) {
        ssize_t n;
        int32_t status;
        if (deadline->timeout_ms > 0) {
            int64_t now = now_ns();
            if (now < 0) return invalidate(channel, DS_IO);
            if (now >= deadline->expires_ns)
                return *transferred ? invalidate(channel, DS_CLOSED) : DS_TIMEOUT;
        }
        if (writing) {
            int flags = 0;
#ifdef MSG_NOSIGNAL
            flags = MSG_NOSIGNAL;
#endif
            n = send(channel->fd, (const char *)buffer + offset, size - offset, flags);
        } else {
            n = recv(channel->fd, (char *)buffer + offset, size - offset, 0);
        }
        if (n > 0) {
            offset += (uint32_t)n;
            *transferred += (uint64_t)n;
            continue;
        }
        if (n == 0) return invalidate(channel, DS_CLOSED);
        if (errno == EINTR) continue;
        if (errno != EAGAIN && errno != EWOULDBLOCK) return invalidate(channel, DS_IO);
        status = wait_ready(channel->fd, writing, deadline);
        if (status == DS_TIMEOUT)
            return *transferred ? invalidate(channel, DS_CLOSED) : DS_TIMEOUT;
        if (status != DS_OK) return invalidate(channel, DS_IO);
    }
    return DS_OK;
}

int32_t ds_send(ds_channel *channel, const void *data, uint32_t size, int32_t timeout_ms) {
    unsigned char header[8] = {'D', 'S', '0', '1', 0, 0, 0, 0};
    uint64_t transferred = 0;
    ds_deadline deadline;
    int32_t status;
    if (channel == NULL || (data == NULL && size != 0)) return DS_INVALID;
    if (channel->fd < 0) return DS_CLOSED;
    if (size > channel->max_message_bytes) return DS_TOO_LARGE;
    status = make_deadline(timeout_ms, &deadline);
    if (status != DS_OK) return status;
    header[4] = (unsigned char)size;
    header[5] = (unsigned char)(size >> 8);
    header[6] = (unsigned char)(size >> 16);
    header[7] = (unsigned char)(size >> 24);
    status = transfer(channel, header, sizeof(header), 1, &deadline, &transferred);
    if (status != DS_OK) return status;
    return transfer(channel, (void *)data, size, 1, &deadline, &transferred);
}

int32_t ds_recv(ds_channel *channel, void *data, uint32_t capacity,
                uint32_t *received_or_required, int32_t timeout_ms) {
    unsigned char header[8];
    uint64_t transferred;
    ds_deadline deadline;
    int32_t status;
    if (received_or_required == NULL) return DS_INVALID;
    *received_or_required = 0;
    if (channel == NULL || (data == NULL && capacity != 0)) return DS_INVALID;
    if (channel->fd < 0) return DS_CLOSED;
    status = make_deadline(timeout_ms, &deadline);
    if (status != DS_OK) return status;
    transferred = channel->pending ? sizeof(header) : 0;
    if (!channel->pending) {
        status = transfer(channel, header, sizeof(header), 0, &deadline, &transferred);
        if (status != DS_OK) return status;
        if (memcmp(header, "DS01", 4) != 0) return invalidate(channel, DS_PROTOCOL);
        channel->pending_size = (uint32_t)header[4] | ((uint32_t)header[5] << 8) |
                                ((uint32_t)header[6] << 16) | ((uint32_t)header[7] << 24);
        if (channel->pending_size > channel->max_message_bytes)
            return invalidate(channel, DS_TOO_LARGE);
        channel->pending = 1;
    }
    *received_or_required = channel->pending_size;
    if (capacity < channel->pending_size) return DS_BUFFER_SMALL;
    status = transfer(channel, data, channel->pending_size, 0, &deadline, &transferred);
    if (status != DS_OK) { *received_or_required = 0; return status; }
    channel->pending = 0;
    return DS_OK;
}

void ds_close(ds_channel *channel) {
    if (channel == NULL) return;
    if (channel->fd >= 0) close(channel->fd);
    free(channel);
}
