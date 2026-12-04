# Contributing

dshare is experimental. Start with [README.md](README.md), [SUMMARY.md](SUMMARY.md), [SKILL.md](SKILL.md) and the [architecture](docs/architecture.md). The [public header](include/dshare.h) is the source of truth for the C call contract.

The default Python API, CLI and browser bridge need Python 3.9+ and no native library. Their implementation belongs in the same installable distribution. For native work, use C99/C++11 compilers and CMake 3.20+. Build and run the configured core tests:

```sh
cmake -S . -B build -DDSHARE_BUILD_TESTS=ON -DDSHARE_BUILD_EXAMPLES=ON
cmake --build build
ctest --test-dir build --output-on-failure --no-tests=error
```

Build the Rust examples before running all binding cases:

```sh
cargo test --manifest-path bindings/rust/Cargo.toml
cargo build --manifest-path bindings/rust/Cargo.toml --examples
python3 tests/test_bindings.py
python3 tests/test_protocol.py
python3 tests/test_python_backend.py
python3 tests/test_shared.py --native --c build/dshare_shared --cpp build/dshare_cpp_shared --rust bindings/rust/target/debug/examples/shared_buffer
python3 tests/test_cli.py
python3 tests/test_web.py
```

Binding build/loading details are in [architecture](docs/architecture.md); see [CLI](docs/cli.md) and [web](docs/web.md) for the user-facing tools. Tests must exercise peer behavior, framing, bounds and failures rather than merely repeat implementation expressions. Binding cases skip when their example binaries are absent; check the skipped count when reporting results. Use loopback endpoints and task-scoped files; avoid depending on accounts or external network services. A wheel-install check must run outside the source tree with `PYTHONPATH` removed, so source imports cannot hide missing packaged files. The [naming record](docs/naming.md) distinguishes package names from preserved native interfaces.

Keep the C ABI narrow: opaque handles, fixed-width values, caller-owned buffers and explicit statuses. Do not leak exceptions, Rust panics, STL objects or language runtime ownership through it. Wire changes require a matching protocol document and interoperability test.

Before a commit, reread and update `SUMMARY.md` and `SKILL.md` when behavior, commands, status or handoff assumptions change. Explicitly check whether each needs an update. Also update documentation and `CHANGELOG.md` for user-visible changes. Record the tests actually run and any unavailable platforms. A new CI configuration is not a passing CI run.

Pull requests should state the problem, resulting behavior, validation and material limitations. Include a small reproduction for bug fixes. Do not commit generated binaries, credentials, benchmark scratch files or code whose license does not permit its inclusion. DirtyDataSharing is inspiration for the problem statement, not vendored source.
