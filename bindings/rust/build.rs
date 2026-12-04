// SPDX-License-Identifier: MIT
use std::{env, path::PathBuf};

fn main() {
    println!("cargo:rerun-if-env-changed=DSHARE_LIB_DIR");
    let manifest = PathBuf::from(env::var_os("CARGO_MANIFEST_DIR").unwrap());
    let directory = env::var_os("DSHARE_LIB_DIR")
        .map(PathBuf::from).unwrap_or_else(|| manifest.join("../../build"));
    let directory = if directory.is_absolute() { directory } else { manifest.join(directory) };
    let directory = directory.canonicalize().unwrap_or(directory);
    println!("cargo:rustc-link-search=native={}", directory.display());
    println!("cargo:rustc-link-lib=dylib=dshare");
    match env::var("CARGO_CFG_TARGET_OS").as_deref() {
        Ok("macos") | Ok("linux") =>
            println!("cargo:rustc-link-arg=-Wl,-rpath,{}", directory.display()),
        _ => {}
    }
}
