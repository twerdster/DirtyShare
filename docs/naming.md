# Naming and package layout

The confirmed official user-facing name is **DirtyShare**. The Python distribution, primary import and CLI command are `dirtyshare`; the browser console is launched with `dirtyshare web`. Registry observations below informed that choice; they do not reserve a name or establish trademark clearance. No package has been published.

Use one Python distribution for the library, command line and browser tool. Separate `-cli` and `-web` distributions would add installation choices without separating runtime dependencies: the initial CLI and HTTP bridge use Python's standard library.

The original C ABI (`ds_*`), native library (`libdshare`), C++ namespace and Rust crate remain `dshare`. A user-facing rename must not silently break those interfaces or the DS01 wire protocol. The Python `dshare` import remains available for compatibility alongside the primary `dirtyshare` import.

## Public registry snapshot

Checked using unauthenticated public metadata endpoints on **4 December 2026**. HTTP 404 means that exact project endpoint did not return a project at the time of the check; it does not guarantee that registration is possible or that a similar name is absent.

| Registry | Exact name | Observed result |
| --- | --- | --- |
| PyPI | [`dds`](https://pypi.org/pypi/dds/json) | Exists: Python wrapper for RTI DDS |
| PyPI | [`dds-cli`](https://pypi.org/pypi/dds-cli/json) | Exists: SciLifeLab Data Delivery System command-line tool |
| PyPI | [`dshare-cli`](https://pypi.org/pypi/dshare-cli/json) | Exists: dShare file/text-sharing command-line client |
| PyPI | [`dshare`](https://pypi.org/pypi/dshare/json) | HTTP 404 |
| PyPI | [`dirtyshare`](https://pypi.org/pypi/dirtyshare/json) | HTTP 404 |
| PyPI | [`dirtyshare-cli`](https://pypi.org/pypi/dirtyshare-cli/json) | HTTP 404 |
| PyPI | [`dirtyshare-web`](https://pypi.org/pypi/dirtyshare-web/json) | HTTP 404 |
| PyPI | [`discoshare`](https://pypi.org/pypi/discoshare/json) | HTTP 404 |
| npm | [`dirtyshare`](https://registry.npmjs.org/dirtyshare), [`dshare`](https://registry.npmjs.org/dshare), [`discoshare`](https://registry.npmjs.org/discoshare) | All HTTP 404 |
| crates.io | [`dirtyshare`](https://crates.io/api/v1/crates/dirtyshare), [`dshare`](https://crates.io/api/v1/crates/dshare), [`discoshare`](https://crates.io/api/v1/crates/discoshare) | All HTTP 404 |

Avoid branding this project simply as DDS: [OMG's Data Distribution Service](https://www.omg.org/omg-dds-portal/) is an established real-time/embedded publish-subscribe standard. This small DS01 byte-message library does not implement that standard.

Before any publication, recheck the exact distribution and command names, ownership, confusingly similar projects and relevant naming rights. This document records a technical naming decision, not legal clearance or a publication action.
