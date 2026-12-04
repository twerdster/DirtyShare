# Python package

Build or install from the repository root, which contains the canonical `pyproject.toml`:

```sh
python -m pip install .
dirtyshare --help
dirtyshare web
```

The Python package, CLI, and local web console use the standard-library TCP backend by default. A native C build is optional. `import dirtyshare` is the public product namespace; `import dshare` remains compatible with the original examples.

For the optional native backend, build the C library using CMake and use `dshare.NativeChannel`, `dshare.native_connect`, or `dshare.native_listen`. An explicit alternate library path can be selected with `DSHARE_LIBRARY`.
