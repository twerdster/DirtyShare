// SPDX-License-Identifier: MIT
use dshare::SharedBuffer;
use std::{env, error::Error};

fn main() -> Result<(), Box<dyn Error>> {
    let args: Vec<String> = env::args().collect();
    if args.len() < 3 { return Err("usage: shared_buffer create NAME SIZE | write NAME TEXT [OFFSET] | read NAME SIZE [OFFSET] | unlink NAME".into()); }
    let name = &args[2];
    match args[1].as_str() {
        "create" => {
            let size: usize = args.get(3).ok_or("missing SIZE")?.parse()?;
            let mut buffer = SharedBuffer::create(name, size)?;
            buffer.close();
        }
        "write" => {
            let text = args.get(3).ok_or("missing TEXT")?;
            let offset: usize = args.get(4).map(String::as_str).unwrap_or("0").parse()?;
            let mut buffer = SharedBuffer::open(name)?;
            buffer.write(text.as_bytes(), offset)?;
        }
        "read" => {
            let size: usize = args.get(3).ok_or("missing SIZE")?.parse()?;
            let offset: usize = args.get(4).map(String::as_str).unwrap_or("0").parse()?;
            let mut buffer = SharedBuffer::open(name)?;
            for byte in buffer.read(size, offset)? { print!("{:02x}", byte); }
            println!();
        }
        "unlink" => dshare::unlink_shared(name, 5000)?,
        _ => return Err("unknown operation".into()),
    }
    Ok(())
}
