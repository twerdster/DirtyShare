// SPDX-License-Identifier: MIT
//! Thin C-ABI bindings. A channel has one owner and is deliberately !Send/!Sync.
//! Build libdshare first; DSHARE_LIB_DIR selects its directory at build time.

use std::{ffi::{c_void, CString}, fmt, marker::PhantomData, ptr::NonNull, rc::Rc};

pub const OK: i32 = 0;
pub const TIMEOUT: i32 = -1;
pub const BUFFER_SMALL: i32 = -2;
pub const TOO_LARGE: i32 = -3;
pub const CLOSED: i32 = -4;
pub const INVALID: i32 = -5;
pub const IO: i32 = -6;
pub const UNSUPPORTED: i32 = -7;
pub const PROTOCOL: i32 = -8;
pub const NOMEM: i32 = -9;

extern "C" {
    fn ds_open(endpoint: *const std::os::raw::c_char, role: u32, maximum: u32,
               timeout_ms: i32, out: *mut *mut c_void) -> i32;
    fn ds_send(channel: *mut c_void, data: *const c_void, size: u32, timeout_ms: i32) -> i32;
    fn ds_recv(channel: *mut c_void, data: *mut c_void, capacity: u32,
               received: *mut u32, timeout_ms: i32) -> i32;
    fn ds_close(channel: *mut c_void);
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Error {
    pub status: i32,
    /// Required byte count after BUFFER_SMALL; zero for other errors.
    pub required: u32,
}
impl fmt::Display for Error {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        let text = match self.status {
            TIMEOUT => "idle timeout", BUFFER_SMALL => "receive buffer too small",
            TOO_LARGE => "message exceeds configured maximum", CLOSED => "channel closed",
            INVALID => "invalid argument", IO => "socket I/O failure",
            UNSUPPORTED => "unsupported endpoint or transport", PROTOCOL => "invalid framing",
            NOMEM => "allocation failure", _ => "unknown dshare error",
        };
        write!(f, "{} (status {}, required {})", text, self.status, self.required)
    }
}
impl std::error::Error for Error {}
pub type Result<T> = std::result::Result<T, Error>;

#[repr(u32)]
#[derive(Debug, Clone, Copy)]
pub enum Role { Connect = 0, Listen = 1 }

pub struct Channel {
    handle: Option<NonNull<c_void>>,
    maximum: u32,
    _single_owner: PhantomData<Rc<()>>,
}

impl Channel {
    pub fn connect(endpoint: &str) -> Result<Self> {
        Self::open(endpoint, Role::Connect, 1024 * 1024, 5000)
    }
    /// Accept one peer; the C library then closes its listening socket.
    pub fn listen(endpoint: &str) -> Result<Self> {
        Self::open(endpoint, Role::Listen, 1024 * 1024, 5000)
    }
    pub fn open(endpoint: &str, role: Role, maximum: u32, timeout_ms: i32) -> Result<Self> {
        let endpoint = CString::new(endpoint).map_err(|_| Error { status: INVALID, required: 0 })?;
        let mut pointer = std::ptr::null_mut();
        let status = unsafe { ds_open(endpoint.as_ptr(), role as u32, maximum, timeout_ms, &mut pointer) };
        check(status, 0)?;
        let handle = NonNull::new(pointer).ok_or(Error { status: INVALID, required: 0 })?;
        Ok(Self { handle: Some(handle), maximum, _single_owner: PhantomData })
    }
    fn pointer(&self) -> Result<*mut c_void> {
        self.handle.map(NonNull::as_ptr).ok_or(Error { status: CLOSED, required: 0 })
    }
    /// Success allows buffer reuse; it does not acknowledge remote processing.
    pub fn send(&mut self, bytes: &[u8]) -> Result<()> { self.send_timeout(bytes, 5000) }
    pub fn send_timeout(&mut self, bytes: &[u8], timeout_ms: i32) -> Result<()> {
        let size = u32::try_from(bytes.len()).map_err(|_| Error { status: TOO_LARGE, required: 0 })?;
        check(unsafe { ds_send(self.pointer()?, bytes.as_ptr().cast(), size, timeout_ms) }, 0)
    }
    pub fn recv_into(&mut self, bytes: &mut [u8]) -> Result<usize> {
        self.recv_into_timeout(bytes, 5000)
    }
    pub fn recv_into_timeout(&mut self, bytes: &mut [u8], timeout_ms: i32) -> Result<usize> {
        let capacity = u32::try_from(bytes.len()).map_err(|_| Error { status: INVALID, required: 0 })?;
        let mut received = 0;
        let status = unsafe { ds_recv(self.pointer()?, bytes.as_mut_ptr().cast(), capacity,
                                      &mut received, timeout_ms) };
        check(status, received)?;
        Ok(received as usize)
    }
    /// Allocates the configured maximum and returns one complete message.
    pub fn recv(&mut self) -> Result<Vec<u8>> { self.recv_timeout(5000) }
    pub fn recv_timeout(&mut self, timeout_ms: i32) -> Result<Vec<u8>> {
        let mut bytes = Vec::new();
        bytes.try_reserve_exact(self.maximum as usize)
            .map_err(|_| Error { status: NOMEM, required: 0 })?;
        bytes.resize(self.maximum as usize, 0);
        let received = self.recv_into_timeout(&mut bytes, timeout_ms)?;
        bytes.truncate(received);
        Ok(bytes)
    }
    pub fn close(&mut self) {
        if let Some(handle) = self.handle.take() { unsafe { ds_close(handle.as_ptr()) }; }
    }
}
impl Drop for Channel { fn drop(&mut self) { self.close(); } }
fn check(status: i32, required: u32) -> Result<()> {
    if status == OK { Ok(()) } else { Err(Error { status, required }) }
}
pub fn connect(endpoint: &str) -> Result<Channel> { Channel::connect(endpoint) }
pub fn listen(endpoint: &str) -> Result<Channel> { Channel::listen(endpoint) }

mod shared;
pub use shared::{SharedBuffer, unlink_shared};
