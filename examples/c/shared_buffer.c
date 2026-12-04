/* SPDX-License-Identifier: MIT */
/* create NAME SIZE | write NAME TEXT [OFFSET] | read NAME SIZE [OFFSET] | unlink NAME */
#include "dshare_shared.h"
#include <errno.h>
#include <inttypes.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static int number(const char *text, uint64_t *value) {
    char *end;
    if (!text || !*text) return 0;
    for (const char *p = text; *p; ++p) if (*p < '0' || *p > '9') return 0;
    errno = 0;
    *value = strtoull(text, &end, 10);
    return errno == 0 && *end == '\0';
}

int main(int argc, char **argv) {
    ds_shared_buffer *buffer = NULL;
    uint64_t size = 0, offset = 0;
    int32_t status = DS_INVALID;
    unsigned char *bytes = NULL;
    if (argc == 3 && strcmp(argv[1], "unlink") == 0) {
        status = ds_shared_unlink(argv[2], 5000);
    } else if (argc == 4 && strcmp(argv[1], "create") == 0 && number(argv[3], &size)) {
        status = ds_shared_open(argv[2], size, 1, 5000, &buffer);
    } else if ((argc == 4 || argc == 5) && (argc != 5 || number(argv[4], &offset))) {
        status = ds_shared_open(argv[2], 0, 0, 5000, &buffer);
        if (status == DS_OK && strcmp(argv[1], "write") == 0) {
            status = ds_shared_write(buffer, offset, argv[3], strlen(argv[3]), 5000);
        } else if (status == DS_OK && strcmp(argv[1], "read") == 0 && number(argv[3], &size) &&
                   size <= SIZE_MAX) {
            const uint64_t capacity = ds_shared_size(buffer);
            if (offset > capacity || size > capacity - offset) {
                status = DS_INVALID;
                goto done;
            }
            bytes = malloc(size ? (size_t)size : 1);
            if (!bytes) status = DS_NOMEM;
            else {
                status = ds_shared_read(buffer, offset, bytes, size, 5000);
                if (status == DS_OK) {
                    for (uint64_t i = 0; i < size; ++i) printf("%02x", bytes[i]);
                    putchar('\n');
                }
            }
        } else if (status == DS_OK) status = DS_INVALID;
    }
done:
    free(bytes);
    ds_shared_close(buffer);
    if (status != DS_OK) {
        fprintf(stderr, "shared buffer operation failed (status %" PRId32 ")\n", status);
        fprintf(stderr, "usage: %s create NAME SIZE | write NAME TEXT [OFFSET] | read NAME SIZE [OFFSET] | unlink NAME\n", argv[0]);
        return 1;
    }
    return 0;
}
