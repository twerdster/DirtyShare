/* SPDX-License-Identifier: MIT */
#include "dshare.h"
#include <stdio.h>
#include <string.h>

int main(int argc, char **argv) {
    ds_channel *channel = NULL;
    const char *message;
    int32_t status;
    if (argc < 2 || argc > 3) {
        fprintf(stderr, "Usage: %s tcp://127.0.0.1:5555 [message]\n", argv[0]);
        return 2;
    }
    message = argc == 3 ? argv[2] : "hello from dshare";
    if (strlen(message) > 1048576) return 2;
    status = ds_open(argv[1], DS_CONNECT, 1048576, 5000, &channel);
    if (status == DS_OK) status = ds_send(channel, message, (uint32_t)strlen(message), 5000);
    ds_close(channel);
    if (status != DS_OK) fprintf(stderr, "dshare status: %d\n", (int)status);
    return status == DS_OK ? 0 : 1;
}
