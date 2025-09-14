pub struct Params { pub level: u32, pub window_kib: u32, pub quantum: u32 }

#[derive(Clone, Copy)]
pub enum Tok { Lit(u8), Match{ len:u32, dist:u32 } }

pub fn encode_lz_middle_out(x: &[u8], p: &Params) -> Vec<Tok> {
    let n = x.len(); let m = n/2;
    let mut t = Vec::with_capacity(n);
    let mut step = 0usize;
    loop {
        let mut progressed = false;
        if m >= step && (m - step) < n {
            t.push(Tok::Lit(x[m - step])); progressed = true;
        }
        if m + step < n && step != 0 {
            t.push(Tok::Lit(x[m + step])); progressed = true;
        }
        if !progressed { break; }
        step += 1;
    }
    t
}