use std::ptr;

use libc::{c_char, c_int, c_void};
use ppc_core::{decode, encode, Params};

#[repr(C)]
pub struct PpcView {
    pub data: *const u8,
    pub size: u64,
}

#[repr(C)]
pub struct PpcBuffer {
    pub data: *mut u8,
    pub size: u64,
    pub capacity: u64,
}

#[repr(C)]
pub struct PpcParams {
    pub core_id: u32,
    pub level: u32,
    pub window_kib: u32,
    pub quantum: u32,
    pub flags: u32,
}

#[repr(C)]
pub struct PpcStatus {
    pub code: c_int,
    pub message: *const c_char,
}

const PPC_OK: c_int = 0;
const PPC_ERR: c_int = 1;
const PPC_NOMEM: c_int = 2;
const PPC_BADARG: c_int = 3;

const OK: &[u8] = b"ok\0";
const BAD_ARGS: &[u8] = b"bad arguments\0";
const ALLOC_FAILED: &[u8] = b"allocation failed\0";
const BUFFER_SMALL: &[u8] = b"output buffer too small\0";
const INVALID_STREAM: &[u8] = b"invalid compressed stream\0";
const BAD_WINDOW: &[u8] = b"window_kib must be <= 64\0";

fn status(code: c_int, message: &'static [u8]) -> PpcStatus {
    PpcStatus {
        code,
        message: message.as_ptr().cast(),
    }
}

unsafe fn input_slice(view: PpcView) -> Result<&'static [u8], PpcStatus> {
    if view.size == 0 {
        return Ok(&[]);
    }
    if view.data.is_null() {
        return Err(status(PPC_BADARG, BAD_ARGS));
    }
    Ok(std::slice::from_raw_parts(view.data, view.size as usize))
}

unsafe fn copy_output(data: &[u8], out: *mut PpcBuffer) -> PpcStatus {
    if out.is_null() {
        return status(PPC_BADARG, BAD_ARGS);
    }

    let out = &mut *out;
    if out.data.is_null() {
        if data.is_empty() {
            out.size = 0;
            out.capacity = 0;
            return status(PPC_OK, OK);
        }

        out.data = libc::malloc(data.len()) as *mut u8;
        if out.data.is_null() {
            return status(PPC_NOMEM, ALLOC_FAILED);
        }
        out.capacity = data.len() as u64;
    } else if out.capacity < data.len() as u64 {
        out.size = data.len() as u64;
        return status(PPC_NOMEM, BUFFER_SMALL);
    }

    if !data.is_empty() {
        ptr::copy_nonoverlapping(data.as_ptr(), out.data, data.len());
    }
    out.size = data.len() as u64;
    status(PPC_OK, OK)
}

#[no_mangle]
pub extern "C" fn ppc_version() -> *const c_char {
    b"ppc 0.2\0".as_ptr().cast()
}

#[no_mangle]
pub extern "C" fn ppc_implementation() -> *const c_char {
    b"rust:lz\0".as_ptr().cast()
}

#[no_mangle]
pub extern "C" fn ppc_malloc(n: u64) -> *mut c_void {
    if n == 0 {
        return ptr::null_mut();
    }
    unsafe { libc::malloc(n as usize) }
}

#[no_mangle]
pub extern "C" fn ppc_free(p: *mut c_void) {
    if !p.is_null() {
        unsafe { libc::free(p) };
    }
}

#[no_mangle]
pub extern "C" fn ppc_encode(
    input: PpcView,
    out: *mut PpcBuffer,
    params: *const PpcParams,
) -> PpcStatus {
    unsafe {
        let input = match input_slice(input) {
            Ok(value) => value,
            Err(error) => return error,
        };

        let mut codec_params = Params::default();
        if let Some(params) = params.as_ref() {
            if params.window_kib > 64 {
                return status(PPC_BADARG, BAD_WINDOW);
            }
            if params.window_kib != 0 {
                codec_params.window_bytes = params.window_kib as usize * 1024;
            }
        }

        let encoded = encode(input, codec_params);
        copy_output(&encoded, out)
    }
}

#[no_mangle]
pub extern "C" fn ppc_decode(input: PpcView, out: *mut PpcBuffer) -> PpcStatus {
    unsafe {
        let input = match input_slice(input) {
            Ok(value) => value,
            Err(error) => return error,
        };

        let decoded = match decode(input) {
            Ok(value) => value,
            Err(_) => return status(PPC_ERR, INVALID_STREAM),
        };

        copy_output(&decoded, out)
    }
}
