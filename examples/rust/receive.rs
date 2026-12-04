// SPDX-License-Identifier: MIT
use std::io::Write;
fn main() -> Result<(), Box<dyn std::error::Error>> {
    let endpoint = std::env::args().nth(1).unwrap_or_else(|| "tcp://127.0.0.1:7001".into());
    let mut channel = dshare::Channel::listen(&endpoint)?;
    std::io::stdout().write_all(&channel.recv()?)?;
    println!();
    Ok(())
}
