use core::*;
use std::ffi::CString;
use std::os::raw::{c_char, c_int, c_uchar, c_ulonglong};

#[repr(C)] pub struct PpcViewT { data:*const c_uchar, size:c_ulonglong }
#[repr(C)] pub struct PpcBufT  { data:*mut c_uchar, size:c_ulonglong, capacity:c_ulonglong }
#[repr(C)] pub struct PpcParamsT { core_id:u32, level:u32, window_kib:u32, quantum:u32, flags:u32 }
#[repr(C)] pub struct PpcStatusT { code:c_int, msg:*const c_char }

#[unsafe(no_mangle)] pub extern "C" fn ppc_version()->*const c_char { CString::new("ppc 0.1").unwrap().into_raw() }
#[unsafe(no_mangle)] pub extern "C" fn ppc_impl()->*const c_char { CString::new("rust:lz").unwrap().into_raw() }

#[unsafe(no_mangle)] pub extern "C" fn ppc_malloc(n:c_ulonglong)->*mut u8 {
    let mut v = Vec::<u8>::with_capacity(n as usize);
    let p = v.as_mut_ptr(); std::mem::forget(v); p
}
#[unsafe(no_mangle)] pub extern "C" fn ppc_free(p:*mut u8){ if !p.is_null(){ unsafe { let _=Vec::from_raw_parts(p,0,0); } } }

#[unsafe(no_mangle)]
pub extern "C" fn ppc_encode(input: PpcViewT, out: *mut PpcBufT, params: *const PpcParamsT) -> PpcStatusT {
    if out.is_null() || input.data.is_null() { return PpcStatusT{code:3,msg:cstr("bad args")} }
    let x = unsafe { std::slice::from_raw_parts(input.data, input.size as usize) };
    let p = unsafe { params.as_ref() }.map(|p| Params{ level:p.level, window_kib:p.window_kib, quantum:p.quantum })
                                     .unwrap_or(Params{level:9,window_kib:64,quantum:16});
    let toks = encode_lz_comprez_out(x, &p);
    let payload = rans_encode_stub(&toks);
    let framed = wrap_container(&payload);
    unsafe {
        let o = &mut *out;
        if o.data.is_null() || (o.capacity as usize) < framed.len() {
            o.data = ppc_malloc(framed.len() as u64);
            if o.data.is_null(){ return PpcStatusT{code:2,msg:cstr("alloc failed")} }
            o.capacity = framed.len() as u64;
        }
        std::ptr::copy_nonoverlapping(framed.as_ptr(), o.data, framed.len());
        o.size = framed.len() as u64;
    }
    ok()
}

#[unsafe(no_mangle)]
pub extern "C" fn ppc_decode(input: PpcViewT, out: *mut PpcBufT) -> PpcStatusT {
    if out.is_null() || input.data.is_null() { return PpcStatusT{code:3,msg:cstr("bad args")} }
    let bs = unsafe { std::slice::from_raw_parts(input.data, input.size as usize) };
    let Some(payload) = unwrap_container(bs) else { return PpcStatusT{code:1,msg:cstr("bad container")} };
    let toks = rans_decode_stub(payload);
    let raw: Vec<u8> = toks.into_iter().filter_map(|t| if let Tok::Lit(b)=t {Some(b)} else {None}).collect();
    unsafe {
        let o = &mut *out;
        if o.data.is_null() || (o.capacity as usize) < raw.len() {
            o.data = ppc_malloc(raw.len() as u64);
            if o.data.is_null(){ return PpcStatusT{code:2,msg:cstr("alloc failed")} }
            o.capacity = raw.len() as u64;
        }
        std::ptr::copy_nonoverlapping(raw.as_ptr(), o.data, raw.len());
        o.size = raw.len() as u64;
    }
    ok()
}

fn ok() -> PpcStatusT { PpcStatusT{code:0,msg:cstr("ok")} }
fn cstr(s:&str)->*const c_char { CString::new(s).unwrap().into_raw() }
