use std::panic::{catch_unwind, UnwindSafe};
use std::ptr;

use libc::{c_char, c_int, c_void};
use ppc_core::{decode_limited, try_encode, CodecError, Params, DEFAULT_MAX_OUTPUT_SIZE};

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
const OUTPUT_LIMIT: &[u8] = b"decoded size exceeds limit\0";
const INTERNAL_ERROR: &[u8] = b"codec failed\0";

fn status(code: c_int, message: &'static [u8]) -> PpcStatus {
    PpcStatus {
        code,
        message: message.as_ptr().cast(),
    }
}

fn guarded(operation: impl FnOnce() -> PpcStatus + UnwindSafe) -> PpcStatus {
    catch_unwind(operation).unwrap_or_else(|_| status(PPC_ERR, INTERNAL_ERROR))
}

fn codec_error(error: CodecError) -> PpcStatus {
    match error {
        CodecError::Allocation => status(PPC_NOMEM, ALLOC_FAILED),
        CodecError::OutputLimit => status(PPC_ERR, OUTPUT_LIMIT),
        CodecError::InvalidStream(_) => status(PPC_ERR, INVALID_STREAM),
    }
}

unsafe fn input_slice(view: &PpcView) -> Result<&[u8], PpcStatus> {
    if view.size == 0 {
        return Ok(&[]);
    }
    if view.data.is_null() || view.size > isize::MAX as u64 {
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
    if n == 0 || n > isize::MAX as u64 {
        return ptr::null_mut();
    }
    unsafe { libc::malloc(n as usize) }
}

/// # Safety
/// Pass null or an unfreed allocation returned by this implementation.
#[no_mangle]
pub unsafe extern "C" fn ppc_free(p: *mut c_void) {
    if !p.is_null() {
        unsafe { libc::free(p) };
    }
}

/// # Safety
/// The input and optional params must be readable for the call. Supply
/// an exclusively writable, initialized output descriptor and capacity.
#[no_mangle]
pub unsafe extern "C" fn ppc_encode(
    input: PpcView,
    out: *mut PpcBuffer,
    params: *const PpcParams,
) -> PpcStatus {
    guarded(|| unsafe {
        if out.is_null() {
            return status(PPC_BADARG, BAD_ARGS);
        }
        let input = match input_slice(&input) {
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

        match try_encode(input, codec_params) {
            Ok(encoded) => copy_output(&encoded, out),
            Err(error) => codec_error(error),
        }
    })
}

/// # Safety
/// Same requirements as ppc_decode_limited.
#[no_mangle]
pub unsafe extern "C" fn ppc_decode(input: PpcView, out: *mut PpcBuffer) -> PpcStatus {
    unsafe { ppc_decode_limited(input, out, DEFAULT_MAX_OUTPUT_SIZE as u64) }
}

/// # Safety
/// The input must be readable for the call. Supply an exclusively
/// writable, initialized output descriptor and capacity.
#[no_mangle]
pub unsafe extern "C" fn ppc_decode_limited(
    input: PpcView,
    out: *mut PpcBuffer,
    max_output_size: u64,
) -> PpcStatus {
    guarded(|| unsafe {
        if out.is_null() || input.data.is_null() {
            return status(PPC_BADARG, BAD_ARGS);
        }
        let input = match input_slice(&input) {
            Ok(value) => value,
            Err(error) => return error,
        };

        let limit = max_output_size.min(isize::MAX as u64) as usize;
        match decode_limited(input, limit) {
            Ok(decoded) => copy_output(&decoded, out),
            Err(error) => codec_error(error),
        }
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    fn view(bytes: &[u8]) -> PpcView {
        PpcView {
            data: bytes.as_ptr(),
            size: bytes.len() as u64,
        }
    }

    fn empty_buffer() -> PpcBuffer {
        PpcBuffer {
            data: ptr::null_mut(),
            size: 0,
            capacity: 0,
        }
    }

    #[test]
    fn limits_and_short_buffers_preserve_caller_storage() {
        let data = b"abcabcabcabc";
        let encoded = try_encode(data, Params::default()).unwrap();
        let mut storage = [42u8; 12];
        let mut output = PpcBuffer {
            data: storage.as_mut_ptr(),
            size: 0,
            capacity: 11,
        };
        unsafe {
            assert_eq!(ppc_decode_limited(view(&encoded), &mut output, 11).code, PPC_ERR);
            assert_eq!(storage, [42; 12]);
            assert_eq!(ppc_decode(view(&encoded), &mut output).code, PPC_NOMEM);
            assert_eq!(output.size, 12);
            assert_eq!(storage, [42; 12]);
            output.capacity = 12;
            assert_eq!(ppc_decode_limited(view(&encoded), &mut output, 12).code, PPC_OK);
            assert_eq!(&storage, data);
        }
    }

    #[test]
    fn allocated_buffers_round_trip() {
        let mut encoded = empty_buffer();
        let mut decoded = empty_buffer();
        let data = b"ABCDABCDABCDABCD";
        unsafe {
            assert_eq!(ppc_encode(view(data), &mut encoded, ptr::null()).code, PPC_OK);
            let bytes = std::slice::from_raw_parts(encoded.data, encoded.size as usize);
            assert_eq!(ppc_decode(view(bytes), &mut decoded).code, PPC_OK);
            assert_eq!(std::slice::from_raw_parts(decoded.data, decoded.size as usize), data);
            ppc_free(encoded.data.cast());
            ppc_free(decoded.data.cast());
        }
    }

    #[test]
    fn invalid_arguments_are_rejected_before_access() {
        let mut output = empty_buffer();
        let null = PpcView { data: ptr::null(), size: 1 };
        unsafe {
            assert_eq!(ppc_encode(null, &mut output, ptr::null()).code, PPC_BADARG);
            assert_eq!(ppc_decode(view(b""), ptr::null_mut()).code, PPC_BADARG);
            assert!(ppc_malloc(u64::MAX).is_null());
            assert!(output.data.is_null());
        }
    }
}
