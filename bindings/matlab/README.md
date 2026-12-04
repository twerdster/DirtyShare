# MATLAB reader source

`getShared.cpp` implements the original `bytes = getShared(name, offset, size)` call using the new shared-buffer C backend. It returns a size-by-one `uint8` array, checks arguments and bounds, and locks each read. No Boost or TCP transport is used.

**Source only: MATLAB is not available in the development environment, so this MEX file has not been built or run in MATLAB.** C, C++, Rust and Python checks do not establish MATLAB support.

From the repository root in MATLAB, after configuring a supported MEX compiler, the intended source build is:

```matlab
mex('-Iinclude', 'bindings/matlab/getShared.cpp', 'src/dshare_shared.c')
% On Linux, add '-lrt' if required by your system's shm_open implementation.
bytes = getShared('camera', 0, 16);
```

A writer must first create and fill a buffer with the same logical name. This is the new portable DirtyShare format; it is not binary-compatible with the old Boost/native-struct object.

Names use character row vectors, e.g. `'camera'`, with 1–63 ASCII letters/digits/underscores/hyphens. Offset and size must be nonnegative exact integer scalars below 2^53. The adapter caches one mapping for repeated reads; changing the name detaches the old mapping. `clear getShared` detaches it explicitly. If an owner unlinks and recreates a name, clear the cached reader before attaching the new object. Reads are snapshots, not notifications that a new frame arrived. Interpret dtype, shape, byte order and frame metadata in your application.

The owner calls explicit unlink after all peers finish; the reader never deletes an object. Process death during a write can leave incomplete contents even though its OS lock is released. Reinitialize before trusting those bytes.

MathWorks references: [MEX C Matrix API](https://www.mathworks.com/help/matlab/cc-mx-matrix-library.html), [numeric-array creation](https://www.mathworks.com/help/matlab/apiref/mxcreatenumericmatrix.html).
