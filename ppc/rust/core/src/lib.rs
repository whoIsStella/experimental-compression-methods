pub struct Params { pub level:u32, pub window_kib:u32, pub quantum:u32 }

#[derive(Clone, Copy)]
pub enum Tok { Lit(u8), Match{ len:u32, dist:u32 } }

pub fn encode_lz_comprez_out(x: &[u8], _p: &Params) -> Vec<Tok> {
    let n=x.len(); let m=n/2; let mut t=Vec::with_capacity(n);
    let mut step=0usize;
    loop {
        let mut prog=false;
        if m>=step && m-step<n { t.push(Tok::Lit(x[m-step])); prog=true; }
        if step>0 && m+step<n { t.push(Tok::Lit(x[m+step])); prog=true; }
        if !prog { break; } step+=1;
    }
    t
}

// Trivial "container" and "rans" stubs for parity
pub fn rans_encode_stub(t:&[Tok])->Vec<u8>{
    let mut bs=Vec::with_capacity(8+t.len()*2);
    bs.extend_from_slice(&(t.len() as u64).to_le_bytes());
    for tk in t {
        match tk {
            Tok::Lit(b) => { bs.push(0); bs.push(*b); }
            Tok::Match{len,dist} => {
                bs.push(1);
                bs.extend_from_slice(&len.to_le_bytes());
                bs.extend_from_slice(&dist.to_le_bytes());
            }
        }
    }
    bs
}
pub fn rans_decode_stub(bs:&[u8])->Vec<Tok>{
    if bs.len()<8 {return vec![];}
    let mut nbuf=[0u8;8]; nbuf.copy_from_slice(&bs[0..8]);
    let m = u64::from_le_bytes(nbuf);
    let mut i=8usize; let mut v=Vec::with_capacity(m as usize);
    for _ in 0..m {
        if i>=bs.len(){ break; }
        let ty=bs[i]; i+=1;
        if ty==0 { if i<bs.len(){ v.push(Tok::Lit(bs[i])); i+=1; } }
        else {
            if i+8<=bs.len(){ i+=8; } // skip len/dist in stub
            v.push(Tok::Match{len:0,dist:0});
        }
    }
    v
}
pub fn wrap_container(payload:&[u8])->Vec<u8>{
    let mut out=Vec::with_capacity(12+payload.len());
    out.extend_from_slice(b"PP\x01\x00");
    out.extend_from_slice(&(payload.len() as u64).to_le_bytes());
    out.extend_from_slice(payload);
    out
}
pub fn unwrap_container(bs: &[u8]) -> Option<&[u8]> {
    const HEADER: usize = 12;

    if bs.len() < HEADER { return None; }
    if &bs[0..3] != b"PP\x01" { return None; }

    let mut lenb = [0u8; 8];
    lenb.copy_from_slice(&bs[4..12]);
    let len = u64::from_le_bytes(lenb) as usize;

    let end = HEADER.checked_add(len)?;
    if end > bs.len() { return None; }

    Some(&bs[HEADER..end])
}


// pub fn unwrap_container<const L: /* Type */>(bs:&[u8])->Option<&[u8]>{
//     if bs.len()<12 {return None;}
//     if &bs[0..3]!=b"PP\x01" {return None;}
//     let mut lenb=[0u8;8]; lenb.copy_from_slice(&bs[4..12]);
//     let L = u64::from_le_bytes(lenb) as usize;
//     if 12+L>bs.len(){return None;}
//     Some(&bs[12..12+l])
// }
