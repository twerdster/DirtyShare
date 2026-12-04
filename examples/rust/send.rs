// SPDX-License-Identifier: MIT
fn main() -> Result<(), Box<dyn std::error::Error>> {
    let args: Vec<String> = std::env::args().collect();
    let endpoint = args.get(1).map(String::as_str).unwrap_or("tcp://127.0.0.1:7001");
    let payload = args.get(2).map(String::as_str).unwrap_or("hello from Rust");
    let mut channel = dshare::Channel::connect(endpoint)?;
    channel.send(payload.as_bytes())?;
    Ok(())
}
