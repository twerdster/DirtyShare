# Named shared-buffer format (version 1)

This addition implements the original DirtyDataSharing model: a named, persistent shared-memory byte array and offset-based reads/writes. It is shared state, not a message queue. Each operation copies bytes. No zero-copy or crash-transaction guarantee is made. The old source is not copied or relicensed.

## Contract for the initial implementation

- POSIX macOS/Linux, same user and host. Names are 1–63 ASCII letters, digits, `_` or `-`.
- Public native additions live in `dshare_shared.h`: opaque `ds_shared_buffer`; `ds_shared_open(name, size, create, timeout_ms, &out)`; `ds_shared_size(handle)`; `ds_shared_write(handle, offset, data, size, timeout_ms)`; `ds_shared_read(handle, offset, data, size, timeout_ms)`; `ds_shared_close(handle)`; `ds_shared_unlink(name, timeout_ms)`. Sizes and offsets are uint64_t, create is uint32_t (0/1), statuses reuse dshare.h. Open clears out on failure. create=1 requires positive size, rejects existing objects (never replaces); create=0 ignores size. NULL writes zero-fill; NULL reads require size=0. close(NULL) is safe. unlink of a missing name succeeds. One caller per native handle.
- Python: `SharedBuffer.create(name, size=1048576, timeout_ms=5000)`, `.open(name, timeout_ms=5000)`, `.write(data, offset=0, timeout_ms=5000)`, `.read(size=None, offset=0, timeout_ms=5000)`, `.read_into(buffer, offset=0, timeout_ms=5000)`, `.size`, `.close()`, `.unlink(timeout_ms=5000)` (allowed after close), context manager; `unlink_shared(name, timeout_ms=5000)`. Default uses stdlib mmap/fcntl/ctypes OS calls without libdshare. `NativeSharedBuffer` selects the separately built C library. Export both through dshare and dirtyshare. SharedBufferError subclasses existing Error with domain-appropriate text and the existing status attribute. Bad caller argument types/ranges may raise ValueError/TypeError; C range errors return DS_INVALID.
- Capacity is positive, at most min(SIZE_MAX-128, INT64_MAX-128), with additional room for final page rounding on Darwin; attaching validates actual size exactly on Linux and page-rounded on Darwin (see below). No automatic resize. Newly created data is zero-filled by the OS.

## Naming, storage and locking

FNV-1a-64 of ASCII name: initial 14695981039346656037, xor each byte then multiply by 1099511628211 modulo 2^64. Lowercase 16-digit hex H. POSIX object `/ds_<uid>_<H>`, where uid is getuid(), decimal with no padding. Data objects are created with mode0600; owner and permission bits must match. Darwin reports no file-type bits for POSIX shm, so do not require S_IFREG there (Linux does). Darwin header inspection uses mmap because pread returns ESPIPE. On Apple ARM64, shm_open is variadic: ctypes declares only its first two fixed arguments and passes mode as ctypes.c_uint to the variadic position. Declaring three fixed arguments passes the mode incorrectly. Full logical name in the header detects a hash collision.

Each name has a stable sidecar `/tmp/dirtyshare-<uid>/<H>.lock`. Directory mode0700, owner current uid, reject symlinks/non-directory. Lock file mode0600, regular, current owner, nlink1, opened with O_NOFOLLOW/CLOEXEC; validate with fstat. Never unlink this lock file during ordinary object unlink: that could split live lock users into separate lock domains. Sidecars are empty metadata, not payload storage.

Use flock on that sidecar: exclusive for create/open/write/unlink, shared for read. Python additionally serializes operations/close on each handle with a threading lock. Keep the mapping and sidecar descriptor open for the handle lifetime. An inherited handle must not be used after fork; open a fresh handle in each child process (record creator PID and reject inherited use). Different fresh handles in the same process must also synchronize.

Timeout -1 waits for the lock, 0 tries once, positive bounds the lock wait with monotonic time and <=1ms backoff; interrupted attempts must not extend it. This bounds lock contention, not copying/allocation/OS setup or Python handle-lock waiting. Always release flock after the copy. Process death releases its file lock; death mid-write can leave partially updated bytes, so reinitialize/recreate before trusting the contents. Multiple calls are not one transaction.

## Header (128 bytes), then payload

| Offset | Bytes | Meaning |
| --- | --- | --- |
| 0 | 8 | ASCII `DSHARE01` |
| 8 | 8 | payload capacity, uint64 little-endian |
| 16 | 64 | logical ASCII name, NUL padded |
| 80 | 48 | reserved, zero |
| 128 | capacity | caller-defined bytes |

Validate magic, logical name, capacity and reserved bytes under the lock before accepting a mapping. Inspect the header through a temporary 128-byte mapping only after fstat reports at least128 bytes. Linux total size must equal128+capacity. Darwin POSIX shm reports page-rounded size, so require ceil((128+capacity)/sysconf(_SC_PAGESIZE))*pagesize there; map only the declared128+capacity. No native pointers, mutex structs or language object layouts are stored in the header.

close only detaches this handle. The owner explicitly unlinks after peers finish. Existing mappings survive unlink; reusing a name creates a different object. No implicit create/reconnect/replay or unlink-existing-on-create behavior. Explicit unlink may clean up a malformed owned object (e.g. interrupted creation); it must reject a valid magic/name header that identifies a different logical name at the same hashed token.
