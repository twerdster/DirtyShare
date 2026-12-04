/* SPDX-License-Identifier: MIT */
#include "dshare.h"
#include <stdio.h>
#include <stdlib.h>

int main(int argc, char **argv) {
    ds_channel *channel = NULL;
    unsigned char *buffer;
    uint32_t size = 0;
    int32_t status;
    if (argc != 2) {
        fprintf(stderr, "Usage: %s tcp://127.0.0.1:5555\n", argv[0]);
        return 2;
    }
    buffer = (unsigned char *)malloc(1048576);
    if (buffer == NULL) return 1;
    status = ds_open(argv[1], DS_LISTEN, 1048576, 30000, &channel);
    if (status == DS_OK) status = ds_recv(channel, buffer, 1048576, &size, 5000);
    if (status == DS_OK) { fwrite(buffer, 1, size, stdout); fputc('\n', stdout); }
    else fprintf(stderr, "dshare status: %d\n", (int)status);
    ds_close(channel);
    free(buffer);
    return status == DS_OK ? 0 : 1;
}
