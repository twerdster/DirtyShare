# Platform and language status

TCP channels use numeric IPv4 endpoints such as `tcp://127.0.0.1:7000`, in both Python's standard-library and optional native implementations. They do not resolve hostnames or provide IPv6, Unix sockets or TLS. The separate `SharedBuffer` API targets same-user POSIX macOS/Linux processes on one host. A configured CI job is not evidence that a hosted run passed; use actual test results when describing support.

## Current development scope

| Area | Scope |
| --- | --- |
| TCP on macOS and Linux | Existing local macOS and hosted macOS/Ubuntu checks; see the live CI workflow for the current revision |
| Shared buffers on macOS and Linux | Implemented for both; local macOS checks, hosted Linux verification pending |
| C | TCP ABI in [dshare.h](../include/dshare.h); shared-buffer ABI in [dshare_shared.h](../include/dshare_shared.h) |
| C++ | Thin TCP and shared-buffer owners/examples over the C ABI |
| Python | Default standard-library TCP and shared-buffer implementations; explicit optional native backends |
| Rust | TCP and shared-buffer FFI owners/examples over the same shared library |
| MATLAB reader | [MEX source](../bindings/matlab) for `getShared(name, offset, size)`; not built or run in MATLAB |
| CLI | Included in the Python distribution; no required native library |
| Browser tool | Local Python HTTP bridge to DS01 TCP; no browser raw-TCP support |
| Other targets below | Planned; no device validation or support claim |

The local test report and [changelog](../CHANGELOG.md) record completed checks. Cross-platform intent does not establish working binaries, packaging or device behavior. The Python wheel contains Python code and browser assets, not native binaries; choosing a native API requires a separately built compatible library.

Named shared buffers require cooperating processes under the same user ID. They use a portable header plus copied byte ranges, rather than language object layouts. Each call is locked, but writes are not crash-transactional and reads do not notify a consumer of new data. See [shared-memory ownership and limits](shared-memory.md). The desktop implementation does not establish shared-memory support on sandboxed mobile systems or an ESP32.

## Planned targets and constraints

| Target | Likely integration | Constraint to address |
| --- | --- | --- |
| Windows | Validate the Python backend; implement native Winsock separately | The POSIX C source is not a Windows backend; no Windows test result is claimed |
| ESP32 / ESP-IDF | C component with lwIP TCP | Smaller bounded buffers, heap budget, FreeRTOS deadlines and hardware/network tests |
| Android native | NDK build; JNI for Kotlin/Java | Package per ABI and integrate app lifecycle/permissions |
| iPhone / Swift | C module or bridging header | Package/sign with the app; account for sandbox and suspension |
| MATLAB desktop runtime validation | Build the existing shared-buffer MEX reader source; other adapters remain future work | Supported compiler, platform-specific binaries, actual MATLAB runs and explicit array conversion |
| Shared memory on other platforms | Platform-specific implementation | Different rendezvous, ownership, synchronization, cleanup and sandbox access |

ESP-IDF provides a BSD-style socket API through [lwIP](https://docs.espressif.com/projects/esp-idf/en/stable/esp32/api-guides/lwip.html), with differences from desktop socket options. Communication between tasks on one chip is a separate use case; [ESP-IDF ring buffers](https://docs.espressif.com/projects/esp-idf/en/latest/esp32/api-reference/system/freertos_additions.html) expose explicit item ownership.

Android's [ASharedMemory API](https://developer.android.com/ndk/reference/group/memory), available from API 26, returns a file descriptor. Its optional name is not a portable open-by-name rendezvous. Sharing requires passing the descriptor through an appropriate Android or Unix-socket mechanism. The [JNI guidance](https://developer.android.com/ndk/guides/jni-tips) applies to Kotlin/Java on Android; [Kotlin/Native C interop](https://kotlinlang.org/docs/native-c-interop.html) is a different binding route.

Swift can [import C APIs](https://developer.apple.com/documentation/swift/imported-c-and-objective-c-apis). Apple's [App Groups](https://developer.apple.com/documentation/xcode/configuring-app-groups) permit shared containers and IPC among eligible apps from the same developer team, with entitlements. iOS may [suspend background apps](https://developer.apple.com/documentation/uikit/about-the-background-execution-sequence); an always-running peer is not guaranteed by a portable transport library.

MATLAB's [published C/C++ interface requirements](https://www.mathworks.com/help/matlab/matlab_external/system-requirements-for-matlab-cpp-library-interface.html) cover desktop `.dll`, `.so` and `.dylib` libraries and supported compilers. Legacy [`loadlibrary`](https://www.mathworks.com/help/matlab/ref/loadlibrary.html) calls C-compatible functions and does not support function-pointer inputs. [MATLAB Mobile](https://www.mathworks.com/products/matlab-mobile.html) connects to a cloud MATLAB session; it does not run a native MATLAB binding on the phone.

For all languages, TCP compatibility requires matching the wire protocol; shared-buffer compatibility requires matching its format and locking contract. Neither exchanges language-owned object layouts. Both APIs copy bytes and do not promise zero-copy access.

The [browser tool](web.md) is served only on the computer running its Python bridge. It does not make a desktop listener accessible from a phone browser or provide mobile packaging. Follow [CLI](cli.md) for terminal use and [architecture](architecture.md) for backend selection and native setup.
