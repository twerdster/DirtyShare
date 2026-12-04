/* SPDX-License-Identifier: MIT */
#ifndef DSHARE_SHARED_H
#define DSHARE_SHARED_H

#include "dshare.h"

#ifdef __cplusplus
extern "C" {
#endif

typedef struct ds_shared_buffer ds_shared_buffer;

/* Named shared state on POSIX macOS/Linux, not a queue. Names contain 1..63
 * ASCII letters, digits, '_' or '-'. create=1 exclusively creates a zero-filled
 * buffer of positive size; existing objects are never replaced. create=0
 * attaches and ignores size. *out is cleared on failure. The mapping persists
 * until close; unlink is an explicit, separate namespace operation.
 * timeout_ms bounds flock contention only (-1 forever, 0 one attempt), not
 * allocation, mapping or the byte copy. One caller at a time per native handle.
 * After fork, open a fresh handle in the child; inherited reads/writes fail. */
int32_t ds_shared_open(const char *name, uint64_t size, uint32_t create,
                       int32_t timeout_ms, ds_shared_buffer **out);

/* Returns the capacity; NULL or an inherited handle returns 0. */
uint64_t ds_shared_size(const ds_shared_buffer *buffer);

/* Copy byte ranges under a cross-process file lock. A NULL write zero-fills;
 * a NULL read destination is valid only with size=0. Out-of-range operations
 * return DS_INVALID without changing data. Zero-size operations allow an
 * offset equal to capacity. Calls are individually synchronized, not a
 * transaction; a process dying mid-write can leave partially updated bytes. */
int32_t ds_shared_write(ds_shared_buffer *buffer, uint64_t offset,
                        const void *data, uint64_t size, int32_t timeout_ms);
int32_t ds_shared_read(ds_shared_buffer *buffer, uint64_t offset,
                       void *data, uint64_t size, int32_t timeout_ms);

/* Detach only. NULL is allowed. A pointer must not be reused after close. */
void ds_shared_close(ds_shared_buffer *buffer);

/* Explicitly remove the name. Existing mappings continue to exist; new opens
 * fail until a new object is created. Missing objects succeed. The stable
 * private lock sidecar remains, avoiding split-lock races among live handles. */
int32_t ds_shared_unlink(const char *name, int32_t timeout_ms);

#ifdef __cplusplus
}
#endif
#endif
