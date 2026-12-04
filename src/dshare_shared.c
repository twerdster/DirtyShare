/* SPDX-License-Identifier: MIT */
#if defined(__linux__) && !defined(_FILE_OFFSET_BITS)
#define _FILE_OFFSET_BITS 64
#endif
#define _POSIX_C_SOURCE 200809L
#ifdef __APPLE__
#define _DARWIN_C_SOURCE
#endif

#include "dshare_shared.h"
#include <errno.h>
#include <fcntl.h>
#include <inttypes.h>
#include <limits.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/file.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <sys/types.h>
#include <time.h>
#include <unistd.h>

#define HEADER_BYTES 128u
#define LOGICAL_BYTES 64u

struct ds_shared_buffer {
    int object_fd;
    int lock_fd;
    unsigned char *mapping;
    size_t mapped_size;
    uint64_t capacity;
    pid_t owner_pid;
};

static const unsigned char magic[8] = {'D','S','H','A','R','E','0','1'};

static int32_t os_status(void) {
    return errno == ENOMEM ? DS_NOMEM : DS_IO;
}

static int valid_timeout(int32_t timeout_ms) { return timeout_ms >= -1; }

static int32_t derive_name(const char *name, char object[64], char leaf[32]) {
    size_t length;
    uint64_t hash = UINT64_C(14695981039346656037);
    if (!name) return DS_INVALID;
    length = strnlen(name, LOGICAL_BYTES);
    if (length == 0 || length >= LOGICAL_BYTES) return DS_INVALID;
    for (size_t i = 0; i < length; ++i) {
        unsigned char c = (unsigned char)name[i];
        if (!((c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') ||
              (c >= '0' && c <= '9') || c == '_' || c == '-')) return DS_INVALID;
        hash = (hash ^ c) * UINT64_C(1099511628211);
    }
    (void)snprintf(object, 64, "/ds_%" PRIuMAX "_%016" PRIx64,
                   (uintmax_t)getuid(), hash);
    (void)snprintf(leaf, 32, "%016" PRIx64 ".lock", hash);
    return DS_OK;
}

static int32_t lock_descriptor(const char *leaf, int *out) {
    char directory[80];
    struct stat info;
    int directory_fd = -1, fd = -1;
    int saved;
    *out = -1;
    (void)snprintf(directory, sizeof(directory), "/tmp/dirtyshare-%" PRIuMAX,
                   (uintmax_t)getuid());
    if (mkdir(directory, 0700) != 0 && errno != EEXIST) return os_status();
    directory_fd = open(directory, O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC);
    if (directory_fd < 0) return os_status();
    if (fstat(directory_fd, &info) != 0) goto io_failure;
    if (!S_ISDIR(info.st_mode) || info.st_uid != getuid() ||
        (info.st_mode & 07777) != 0700) goto invalid;
    fd = openat(directory_fd, leaf, O_RDWR | O_CREAT | O_NOFOLLOW | O_CLOEXEC, 0600);
    if (fd < 0) goto io_failure;
    if (fstat(fd, &info) != 0) goto io_failure;
    if (!S_ISREG(info.st_mode) || info.st_uid != getuid() ||
        (info.st_mode & 07777) != 0600 || info.st_nlink != 1) goto invalid;
    (void)close(directory_fd);
    *out = fd;
    return DS_OK;
invalid:
    saved = EACCES;
    if (fd >= 0) (void)close(fd);
    (void)close(directory_fd);
    errno = saved;
    return DS_IO;
io_failure:
    saved = errno;
    if (fd >= 0) (void)close(fd);
    (void)close(directory_fd);
    errno = saved;
    return os_status();
}

static int64_t monotonic_ns(void) {
    struct timespec now;
    if (clock_gettime(CLOCK_MONOTONIC, &now) != 0) return -1;
    return (int64_t)now.tv_sec * INT64_C(1000000000) + now.tv_nsec;
}

static int32_t take_lock(int fd, int operation, int32_t timeout_ms) {
    int64_t deadline = 0;
    int attempted = 0;
    if (!valid_timeout(timeout_ms)) return DS_INVALID;
    if (timeout_ms > 0) {
        int64_t now = monotonic_ns();
        if (now < 0) return DS_IO;
        if (now > INT64_MAX - (int64_t)timeout_ms * INT64_C(1000000)) return DS_IO;
        deadline = now + (int64_t)timeout_ms * INT64_C(1000000);
    }
    for (;;) {
        if (attempted && timeout_ms > 0) {
            int64_t now = monotonic_ns();
            if (now < 0) return DS_IO;
            if (now >= deadline) return DS_TIMEOUT;
        }
        attempted = 1;
        if (flock(fd, operation | LOCK_NB) == 0) return DS_OK;
        if (errno != EINTR && errno != EWOULDBLOCK && errno != EAGAIN) return os_status();
        if (timeout_ms == 0) return DS_TIMEOUT;
        if (timeout_ms > 0) {
            int64_t now = monotonic_ns();
            struct timespec pause;
            int64_t remaining;
            if (now < 0) return DS_IO;
            remaining = deadline - now;
            if (remaining <= 0) return DS_TIMEOUT;
            pause.tv_sec = 0;
            pause.tv_nsec = (long)(remaining < INT64_C(1000000) ? remaining : INT64_C(1000000));
            (void)nanosleep(&pause, NULL);
        } else {
            struct timespec pause = {0, 1000000};
            (void)nanosleep(&pause, NULL);
        }
    }
}

static int32_t drop_lock(int fd) {
    for (;;) {
        if (flock(fd, LOCK_UN) == 0) return DS_OK;
        if (errno != EINTR) return os_status();
    }
}

static int capacity_valid(uint64_t size) {
    uint64_t maximum = (uint64_t)SIZE_MAX;
    if (maximum > (uint64_t)INT64_MAX) maximum = (uint64_t)INT64_MAX;
#ifdef __APPLE__
    {
        long page = sysconf(_SC_PAGESIZE);
        if (page <= 0 || maximum < (uint64_t)page - 1u) return 0;
        maximum -= (uint64_t)page - 1u;
    }
#endif
    return size > 0 && maximum >= HEADER_BYTES && size <= maximum - HEADER_BYTES;
}

static uint64_t load_u64(const unsigned char *bytes) {
    uint64_t value = 0;
    for (unsigned i = 0; i < 8; ++i) value |= (uint64_t)bytes[i] << (8u * i);
    return value;
}

static void store_u64(unsigned char *bytes, uint64_t value) {
    for (unsigned i = 0; i < 8; ++i) bytes[i] = (unsigned char)(value >> (8u * i));
}

static int private_object(const struct stat *info) {
    if (info->st_uid != getuid()) return 0;
#ifdef __APPLE__
    /* Darwin POSIX-shm reports permission bits but no regular-file type. */
    return (info->st_mode & 07777) == 0600;
#endif
    return S_ISREG(info->st_mode) && (info->st_mode & 07777) == 0600;
}

static int exact_storage_size(uint64_t capacity, off_t actual) {
    uint64_t expected = capacity + HEADER_BYTES;
    if (actual < 0) return 0;
#ifdef __APPLE__
    {
        long page = sysconf(_SC_PAGESIZE);
        if (page <= 0 || expected > UINT64_MAX - ((uint64_t)page - 1u)) return 0;
        expected = ((expected + (uint64_t)page - 1u) / (uint64_t)page) * (uint64_t)page;
    }
#endif
    return (uint64_t)actual == expected;
}

static int logical_name_matches(const unsigned char *header, const char *name) {
    unsigned char expected[LOGICAL_BYTES] = {0};
    memcpy(expected, name, strlen(name));
    return memcmp(header + 16, expected, LOGICAL_BYTES) == 0;
}

int32_t ds_shared_open(const char *name, uint64_t size, uint32_t create,
                       int32_t timeout_ms, ds_shared_buffer **out) {
    char object[64], leaf[32];
    int32_t status;
    int lock_fd = -1, object_fd = -1, locked = 0, created = 0;
    unsigned char *mapping = MAP_FAILED;
    size_t mapped_size = 0;
    struct stat info;
    ds_shared_buffer *buffer = NULL;
    if (!out) return DS_INVALID;
    *out = NULL;
    if (create > 1 || !valid_timeout(timeout_ms) || (create && !capacity_valid(size))) return DS_INVALID;
    status = derive_name(name, object, leaf);
    if (status != DS_OK) return status;
    status = lock_descriptor(leaf, &lock_fd);
    if (status != DS_OK) return status;
    status = take_lock(lock_fd, LOCK_EX, timeout_ms);
    if (status != DS_OK) goto failure;
    locked = 1;
    object_fd = shm_open(object, O_RDWR | (create ? O_CREAT | O_EXCL : 0), 0600);
    if (object_fd < 0) { status = os_status(); goto failure; }
    created = create != 0;
    if (fcntl(object_fd, F_SETFD, FD_CLOEXEC) != 0) { status = os_status(); goto failure; }
    if (create && ftruncate(object_fd, (off_t)(size + HEADER_BYTES)) != 0) {
        status = os_status(); goto failure;
    }
    if (fstat(object_fd, &info) != 0) { status = os_status(); goto failure; }
    if (!private_object(&info)) { status = DS_IO; errno = EACCES; goto failure; }
    if (!create) {
        unsigned char *header;
        if (info.st_size < HEADER_BYTES) { status = DS_PROTOCOL; goto failure; }
        header = mmap(NULL, HEADER_BYTES, PROT_READ, MAP_SHARED, object_fd, 0);
        if (header == MAP_FAILED) { status = os_status(); goto failure; }
        status = DS_PROTOCOL;
        size = load_u64(header + 8);
        if (memcmp(header, magic, sizeof(magic)) == 0 && logical_name_matches(header, name) &&
            capacity_valid(size) && exact_storage_size(size, info.st_size)) {
            status = DS_OK;
            for (size_t i = 80; i < HEADER_BYTES; ++i) {
                if (header[i] != 0) { status = DS_PROTOCOL; break; }
            }
        }
        (void)munmap(header, HEADER_BYTES);
        if (status != DS_OK) goto failure;
    } else if (!exact_storage_size(size, info.st_size)) {
        status = DS_PROTOCOL; goto failure;
    }
    mapped_size = (size_t)(size + HEADER_BYTES);
    mapping = mmap(NULL, mapped_size, PROT_READ | PROT_WRITE, MAP_SHARED, object_fd, 0);
    if (mapping == MAP_FAILED) { status = os_status(); goto failure; }
    if (create) {
        unsigned char header[HEADER_BYTES] = {0};
        memcpy(header, magic, sizeof(magic));
        store_u64(header + 8, size);
        memcpy(header + 16, name, strlen(name));
        memcpy(mapping, header, HEADER_BYTES);
    }
    buffer = calloc(1, sizeof(*buffer));
    if (!buffer) { status = DS_NOMEM; goto failure; }
    buffer->object_fd = object_fd;
    buffer->lock_fd = lock_fd;
    buffer->mapping = mapping;
    buffer->mapped_size = mapped_size;
    buffer->capacity = size;
    buffer->owner_pid = getpid();
    status = drop_lock(lock_fd);
    locked = 0;
    if (status != DS_OK) goto failure;
    *out = buffer;
    return DS_OK;
failure:
    {
        int saved = errno;
        free(buffer);
        if (mapping != MAP_FAILED) (void)munmap(mapping, mapped_size);
        if (object_fd >= 0) (void)close(object_fd);
        if (created) (void)shm_unlink(object);
        if (locked) (void)drop_lock(lock_fd);
        if (lock_fd >= 0) (void)close(lock_fd);
        errno = saved;
    }
    return status;
}

uint64_t ds_shared_size(const ds_shared_buffer *buffer) {
    return buffer && buffer->owner_pid == getpid() ? buffer->capacity : 0;
}

static int32_t copy_range(ds_shared_buffer *buffer, uint64_t offset, void *data,
                           uint64_t size, int writing, int32_t timeout_ms) {
    int32_t status;
    if (!buffer || buffer->owner_pid != getpid()) return DS_CLOSED;
    if (!valid_timeout(timeout_ms) || offset > buffer->capacity ||
        size > buffer->capacity - offset || (!writing && !data && size)) return DS_INVALID;
    status = take_lock(buffer->lock_fd, writing ? LOCK_EX : LOCK_SH, timeout_ms);
    if (status != DS_OK) return status;
    if (size) {
        unsigned char *shared = buffer->mapping + HEADER_BYTES + (size_t)offset;
        if (!writing) memcpy(data, shared, (size_t)size);
        else if (data) memcpy(shared, data, (size_t)size);
        else memset(shared, 0, (size_t)size);
    }
    return drop_lock(buffer->lock_fd);
}

int32_t ds_shared_write(ds_shared_buffer *buffer, uint64_t offset,
                        const void *data, uint64_t size, int32_t timeout_ms) {
    return copy_range(buffer, offset, (void *)data, size, 1, timeout_ms);
}

int32_t ds_shared_read(ds_shared_buffer *buffer, uint64_t offset,
                       void *data, uint64_t size, int32_t timeout_ms) {
    return copy_range(buffer, offset, data, size, 0, timeout_ms);
}

void ds_shared_close(ds_shared_buffer *buffer) {
    if (!buffer) return;
    (void)munmap(buffer->mapping, buffer->mapped_size);
    (void)close(buffer->object_fd);
    (void)close(buffer->lock_fd);
    free(buffer);
}

int32_t ds_shared_unlink(const char *name, int32_t timeout_ms) {
    char object[64], leaf[32];
    int lock_fd = -1, object_fd = -1;
    int32_t status;
    struct stat info;
    if (!valid_timeout(timeout_ms)) return DS_INVALID;
    status = derive_name(name, object, leaf);
    if (status != DS_OK) return status;
    status = lock_descriptor(leaf, &lock_fd);
    if (status != DS_OK) return status;
    status = take_lock(lock_fd, LOCK_EX, timeout_ms);
    if (status != DS_OK) goto done;
    object_fd = shm_open(object, O_RDWR, 0600);
    if (object_fd < 0) {
        status = errno == ENOENT ? DS_OK : os_status();
        goto unlock;
    }
    if (fcntl(object_fd, F_SETFD, FD_CLOEXEC) != 0 || fstat(object_fd, &info) != 0) {
        status = os_status(); goto unlock;
    }
    if (!private_object(&info)) { errno = EACCES; status = DS_IO; goto unlock; }
    if (info.st_size >= HEADER_BYTES) {
        unsigned char *header = mmap(NULL, HEADER_BYTES, PROT_READ, MAP_SHARED, object_fd, 0);
        if (header == MAP_FAILED) { status = os_status(); goto unlock; }
        if (memcmp(header, magic, sizeof(magic)) == 0 && !logical_name_matches(header, name)) {
            (void)munmap(header, HEADER_BYTES);
            status = DS_PROTOCOL;
            goto unlock;
        }
        (void)munmap(header, HEADER_BYTES);
    }
    status = shm_unlink(object) == 0 || errno == ENOENT ? DS_OK : os_status();
unlock:
    if (object_fd >= 0) (void)close(object_fd);
    {
        int32_t released = drop_lock(lock_fd);
        if (status == DS_OK) status = released;
    }
done:
    if (lock_fd >= 0) (void)close(lock_fd);
    return status;
}
