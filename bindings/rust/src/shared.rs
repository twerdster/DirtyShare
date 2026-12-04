// SPDX-License-Identifier: MIT
//! Named shared-memory byte ranges. Copies bytes; this is not a message queue.
use crate::{check, Error, Result, CLOSED, INVALID, NOMEM, PROTOCOL};
use std::{ffi::{c_void, CString}, marker::PhantomData, ptr::NonNull, rc::Rc};

extern "C" {
    fn ds_shared_open(name: *const std::os::raw::c_char, size: u64, create: u32,
                      timeout_ms: i32, out: *mut *mut c_void) -> i32;
    fn ds_shared_size(buffer: *mut c_void) -> u64;
    fn ds_shared_write(buffer: *mut c_void, offset: u64, data: *const c_void,
                       size: u64, timeout_ms: i32) -> i32;
    fn ds_shared_read(buffer: *mut c_void, offset: u64, data: *mut c_void,
                      size: u64, timeout_ms: i32) -> i32;
    fn ds_shared_close(buffer: *mut c_void);
    fn ds_shared_unlink(name: *const std::os::raw::c_char, timeout_ms: i32) -> i32;
}

/// Persistent mapping of a named byte buffer, for one caller at a time.
///
/// Every read/write is synchronized across cooperating handles/processes.
/// Multiple calls are not a transaction. Death during a write may leave partial
/// contents; reinitialize before trusting them. Close detaches without unlinking.
/// Open a fresh handle in a child after fork; inherited native handles are rejected.
/// This owner is deliberately !Send/!Sync, matching Channel.
pub struct SharedBuffer {
    handle: Option<NonNull<c_void>>,
    name: CString,
    size: u64,
    pid: u32,
    _single_owner: PhantomData<Rc<()>>,
}

impl SharedBuffer {
    pub fn create(name: &str, size: usize) -> Result<Self> {
        Self::open_options(name, size as u64, true, 5000)
    }
    pub fn open(name: &str) -> Result<Self> {
        Self::open_options(name, 0, false, 5000)
    }
    /// timeout_ms bounds waiting for the cross-process lock, not copying or OS setup.
    pub fn open_options(name: &str, size: u64, create: bool, timeout_ms: i32) -> Result<Self> {
        let name = CString::new(name).map_err(|_| Error { status: INVALID, required: 0 })?;
        let mut pointer = std::ptr::null_mut();
        check(unsafe { ds_shared_open(name.as_ptr(), size, create as u32, timeout_ms,
                                      &mut pointer) }, 0)?;
        let handle = NonNull::new(pointer).ok_or(Error { status: PROTOCOL, required: 0 })?;
        let size = unsafe { ds_shared_size(handle.as_ptr()) };
        if size == 0 {
            unsafe { ds_shared_close(handle.as_ptr()) };
            return Err(Error { status: PROTOCOL, required: 0 });
        }
        Ok(Self { handle: Some(handle), name, size, pid: std::process::id(), _single_owner: PhantomData })
    }
    fn pointer(&self) -> Result<*mut c_void> {
        if std::process::id() != self.pid { return Err(Error { status: CLOSED, required: 0 }); }
        self.handle.map(NonNull::as_ptr).ok_or(Error { status: CLOSED, required: 0 })
    }
    pub fn size(&self) -> u64 { self.size }
    pub fn write(&mut self, bytes: &[u8], offset: usize) -> Result<()> {
        self.write_timeout(bytes, offset, 5000)
    }
    pub fn write_timeout(&mut self, bytes: &[u8], offset: usize, timeout_ms: i32) -> Result<()> {
        check(unsafe { ds_shared_write(self.pointer()?, offset as u64, bytes.as_ptr().cast(),
                                       bytes.len() as u64, timeout_ms) }, 0)
    }
    pub fn read_into(&mut self, bytes: &mut [u8], offset: usize) -> Result<usize> {
        self.read_into_timeout(bytes, offset, 5000)
    }
    pub fn read_into_timeout(&mut self, bytes: &mut [u8], offset: usize,
                             timeout_ms: i32) -> Result<usize> {
        check(unsafe { ds_shared_read(self.pointer()?, offset as u64, bytes.as_mut_ptr().cast(),
                                      bytes.len() as u64, timeout_ms) }, 0)?;
        Ok(bytes.len())
    }
    pub fn read(&mut self, size: usize, offset: usize) -> Result<Vec<u8>> {
        if (offset as u64) > self.size || (size as u64) > self.size - offset as u64 {
            return Err(Error { status: INVALID, required: 0 });
        }
        let mut bytes = Vec::new();
        bytes.try_reserve_exact(size).map_err(|_| Error { status: NOMEM, required: 0 })?;
        bytes.resize(size, 0);
        self.read_into(&mut bytes, offset)?;
        Ok(bytes)
    }
    /// Explicitly removes the name; existing mappings survive until detached.
    pub fn unlink(&self) -> Result<()> {
        if std::process::id() != self.pid { return Err(Error { status: CLOSED, required: 0 }); }
        check(unsafe { ds_shared_unlink(self.name.as_ptr(), 5000) }, 0)
    }
    pub fn close(&mut self) {
        if let Some(handle) = self.handle.take() { unsafe { ds_shared_close(handle.as_ptr()) }; }
    }
}
impl Drop for SharedBuffer { fn drop(&mut self) { self.close(); } }

/// Explicit owner cleanup, including after its mapping has been closed.
pub fn unlink_shared(name: &str, timeout_ms: i32) -> Result<()> {
    let name = CString::new(name).map_err(|_| Error { status: INVALID, required: 0 })?;
    check(unsafe { ds_shared_unlink(name.as_ptr(), timeout_ms) }, 0)
}
