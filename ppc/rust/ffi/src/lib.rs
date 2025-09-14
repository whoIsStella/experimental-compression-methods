#[no_mangle]
pub extern "C" fn ppc_encode(in_ptr:*const u8, in_len:u64, out_ptr:*mut u8, out_cap:u64, params:*const Params) -> Status { /* ... */ }
