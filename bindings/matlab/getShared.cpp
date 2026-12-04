// SPDX-License-Identifier: MIT
// bytes = getShared(name, offset, size); source provided, MATLAB runtime unverified.
#include "mex.h"
#include "dshare_shared.h"
#include <cmath>
#include <cstdint>
#include <cstring>
#include <limits>

static ds_shared_buffer* cached = nullptr;
static char cached_name[64] = {0};
static bool exit_registered = false;

static void detach() {
    ds_shared_close(cached);
    cached = nullptr;
    cached_name[0] = '\0';
}
static std::uint64_t byte_count(const mxArray* argument) {
    if (!mxIsNumeric(argument) || mxIsComplex(argument) ||
        mxGetNumberOfElements(argument) != 1)
        mexErrMsgIdAndTxt("DirtyShare:argument", "Offset and size must be real numeric scalars.");
    const double value = mxGetScalar(argument);
    if (!std::isfinite(value) || value < 0 || value > 9007199254740991.0 ||
        std::floor(value) != value)
        mexErrMsgIdAndTxt("DirtyShare:argument", "Offset and size must be nonnegative exact integers below 2^53.");
    return static_cast<std::uint64_t>(value);
}

void mexFunction(int nlhs, mxArray* plhs[], int nrhs, const mxArray* prhs[]) {
    if (nrhs != 3 || nlhs != 1)
        mexErrMsgIdAndTxt("DirtyShare:usage", "Use bytes = getShared(name, offset, size).");
    if (!mxIsChar(prhs[0]) || mxGetM(prhs[0]) != 1)
        mexErrMsgIdAndTxt("DirtyShare:name", "Name must be a character row vector.");
    const mwSize count = mxGetNumberOfElements(prhs[0]);
    if (count == 0 || count > 63)
        mexErrMsgIdAndTxt("DirtyShare:name", "Name must have 1 to 63 ASCII letters, digits, underscores or hyphens.");
    char name[64] = {0};
    const mxChar* characters = mxGetChars(prhs[0]);
    for (mwSize i = 0; i < count; ++i) {
        const mxChar c = characters[i];
        if (!((c >= 'A' && c <= 'Z') || (c >= 'a' && c <= 'z') ||
              (c >= '0' && c <= '9') || c == '_' || c == '-'))
            mexErrMsgIdAndTxt("DirtyShare:name", "Name contains unsupported characters.");
        name[i] = static_cast<char>(c);
    }
    const std::uint64_t offset = byte_count(prhs[1]);
    const std::uint64_t size = byte_count(prhs[2]);
    if (size > std::numeric_limits<mwSize>::max())
        mexErrMsgIdAndTxt("DirtyShare:size", "Size exceeds this MATLAB build's array limit.");
    if (!exit_registered) {
        if (mexAtExit(detach) != 0)
            mexErrMsgIdAndTxt("DirtyShare:cleanup", "Could not register mapping cleanup.");
        exit_registered = true;
    }
    if (!cached || std::strcmp(name, cached_name) != 0) {
        detach();
        const std::int32_t status = ds_shared_open(name, 0, 0, 5000, &cached);
        if (status != DS_OK)
            mexErrMsgIdAndTxt("DirtyShare:open", "Cannot open shared buffer (status %d).", static_cast<int>(status));
        std::memcpy(cached_name, name, sizeof(name));
    }
    const std::uint64_t capacity = ds_shared_size(cached);
    if (offset > capacity || size > capacity - offset)
        mexErrMsgIdAndTxt("DirtyShare:bounds", "Requested range is outside the shared buffer.");
    // The cached mapping is owned until clear getShared / MATLAB exit, including
    // if mxCreateNumericMatrix reports an allocation error through the MEX API.
    plhs[0] = mxCreateNumericMatrix(static_cast<mwSize>(size), 1, mxUINT8_CLASS, mxREAL);
    const std::int32_t status = ds_shared_read(cached, offset, mxGetData(plhs[0]), size, 5000);
    if (status != DS_OK) {
        mxDestroyArray(plhs[0]);
        plhs[0] = nullptr;
        mexErrMsgIdAndTxt("DirtyShare:read", "Shared buffer read failed (status %d).", static_cast<int>(status));
    }
}
