use std::collections::HashMap;

const MAGIC: &[u8; 4] = b"PPC1";
const HEADER_SIZE: usize = 12;
const MIN_MATCH: usize = 4;
const MAX_MATCH: usize = 131;
const MAX_LITERAL: usize = 128;
const MAX_DISTANCE: usize = 65_535;

#[derive(Clone, Copy, Debug)]
pub struct Params {
    pub window_bytes: usize,
}

impl Default for Params {
    fn default() -> Self {
        Self {
            window_bytes: 64 * 1024,
        }
    }
}

fn key4(data: &[u8], pos: usize) -> u32 {
    u32::from(data[pos])
        | (u32::from(data[pos + 1]) << 8)
        | (u32::from(data[pos + 2]) << 16)
        | (u32::from(data[pos + 3]) << 24)
}

fn flush_literals(data: &[u8], mut begin: usize, end: usize, out: &mut Vec<u8>) {
    while begin < end {
        let len = usize::min(MAX_LITERAL, end - begin);
        out.push((len - 1) as u8);
        out.extend_from_slice(&data[begin..begin + len]);
        begin += len;
    }
}

pub fn encode(data: &[u8], params: Params) -> Vec<u8> {
    let window = params
        .window_bytes
        .max(MIN_MATCH)
        .min(MAX_DISTANCE);

    let mut out = Vec::with_capacity(data.len() + HEADER_SIZE);
    out.extend_from_slice(MAGIC);
    out.extend_from_slice(&(data.len() as u64).to_le_bytes());

    let mut last: HashMap<u32, usize> = HashMap::new();
    let mut literal_begin = 0usize;
    let mut pos = 0usize;

    while pos < data.len() {
        let mut match_len = 0usize;
        let mut match_dist = 0usize;

        if pos + MIN_MATCH <= data.len() {
            let key = key4(data, pos);
            if let Some(&previous) = last.get(&key) {
                if pos > previous {
                    let dist = pos - previous;
                    if dist <= window && dist <= MAX_DISTANCE {
                        let max_len = usize::min(MAX_MATCH, data.len() - pos);
                        let mut len = 0usize;

                        while len < max_len
                            && data[previous + (len % dist)] == data[pos + len]
                        {
                            len += 1;
                        }

                        if len >= MIN_MATCH {
                            match_len = len;
                            match_dist = dist;
                        }
                    }
                }
            }
        }

        if match_len >= MIN_MATCH {
            flush_literals(data, literal_begin, pos, &mut out);

            out.push(0x80 | ((match_len - MIN_MATCH) as u8));
            out.push((match_dist & 0xff) as u8);
            out.push(((match_dist >> 8) & 0xff) as u8);

            let end = pos + match_len;
            for i in pos..end {
                if i + MIN_MATCH <= data.len() {
                    last.insert(key4(data, i), i);
                }
            }

            pos = end;
            literal_begin = pos;
        } else {
            if pos + MIN_MATCH <= data.len() {
                last.insert(key4(data, pos), pos);
            }
            pos += 1;

            if pos - literal_begin == MAX_LITERAL {
                flush_literals(data, literal_begin, pos, &mut out);
                literal_begin = pos;
            }
        }
    }

    flush_literals(data, literal_begin, data.len(), &mut out);
    out
}

pub fn decode(data: &[u8]) -> Result<Vec<u8>, String> {
    if data.len() < HEADER_SIZE {
        return Err("truncated header".into());
    }
    if &data[..4] != MAGIC {
        return Err("bad magic".into());
    }

    let mut len_bytes = [0u8; 8];
    len_bytes.copy_from_slice(&data[4..12]);
    let expected_u64 = u64::from_le_bytes(len_bytes);
    let expected = usize::try_from(expected_u64)
        .map_err(|_| "decoded size is too large".to_string())?;

    let mut out = Vec::with_capacity(expected);
    let mut i = HEADER_SIZE;

    while out.len() < expected {
        if i >= data.len() {
            return Err("truncated token stream".into());
        }

        let tag = data[i];
        i += 1;

        if tag & 0x80 == 0 {
            let len = usize::from(tag) + 1;
            if i + len > data.len() || out.len() + len > expected {
                return Err("invalid literal run".into());
            }
            out.extend_from_slice(&data[i..i + len]);
            i += len;
        } else {
            let len = usize::from(tag & 0x7f) + MIN_MATCH;
            if i + 2 > data.len() {
                return Err("truncated match".into());
            }

            let dist = usize::from(data[i]) | (usize::from(data[i + 1]) << 8);
            i += 2;

            if dist == 0 || dist > out.len() || out.len() + len > expected {
                return Err("invalid match".into());
            }

            for _ in 0..len {
                let value = out[out.len() - dist];
                out.push(value);
            }
        }
    }

    if i != data.len() {
        return Err("trailing bytes".into());
    }

    Ok(out)
}

#[cfg(test)]
mod tests {
    use super::{decode, encode, Params};

    fn round_trip(data: &[u8]) {
        let encoded = encode(data, Params::default());
        let decoded = decode(&encoded).expect("decode failed");
        assert_eq!(decoded, data);
    }

    #[test]
    fn empty_round_trip() {
        round_trip(b"");
    }

    #[test]
    fn repeated_data_compresses_and_round_trips() {
        let data = vec![b'A'; 4096];
        let encoded = encode(&data, Params::default());
        assert!(encoded.len() < data.len());
        assert_eq!(decode(&encoded).unwrap(), data);
    }

    #[test]
    fn mixed_data_round_trips() {
        round_trip(b"compression compression compression 1234567890");
    }

    #[test]
    fn deterministic_random_round_trip() {
        let mut x = 0x1234_5678u32;
        let mut data = vec![0u8; 8192];
        for byte in &mut data {
            x ^= x << 13;
            x ^= x >> 17;
            x ^= x << 5;
            *byte = (x & 0xff) as u8;
        }
        round_trip(&data);
    }

    #[test]
    fn corruption_is_rejected() {
        let bad = b"PPC1\x01\x00\x00\x00\x00\x00\x00\x00";
        assert!(decode(bad).is_err());
    }
}
