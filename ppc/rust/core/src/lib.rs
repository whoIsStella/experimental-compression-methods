use std::collections::HashMap;
use std::fmt;

const MAGIC: &[u8; 4] = b"PPC1";
const HEADER_SIZE: usize = 12;
const MIN_MATCH: usize = 4;
const MAX_MATCH: usize = 131;
const MAX_LITERAL: usize = 128;
const MAX_DISTANCE: usize = 65_535;
pub const DEFAULT_MAX_OUTPUT_SIZE: usize = 256 * 1024 * 1024;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum CodecError {
    Allocation,
    OutputLimit,
    InvalidStream(&'static str),
}

impl fmt::Display for CodecError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(match self {
            Self::Allocation => "allocation failed",
            Self::OutputLimit => "decoded size exceeds limit",
            Self::InvalidStream(reason) => reason,
        })
    }
}

impl std::error::Error for CodecError {}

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

// Call after lookup so a match exactly one window back remains legal.
// A repeated key may already refer to a newer position in the window.
fn remember(
    last: &mut HashMap<u32, usize>,
    data: &[u8],
    pos: usize,
    window: usize,
) -> Result<(), CodecError> {
    if data.len() - pos < MIN_MATCH {
        return Ok(());
    }
    if pos >= window {
        let expired = pos - window;
        let key = key4(data, expired);
        if last.get(&key) == Some(&expired) {
            last.remove(&key);
        }
    }
    last.try_reserve(1).map_err(|_| CodecError::Allocation)?;
    last.insert(key4(data, pos), pos);
    Ok(())
}

/// Compatibility interface. Use try_encode to handle allocation failure.
pub fn encode(data: &[u8], params: Params) -> Vec<u8> {
    try_encode(data, params).expect("PPC1 encode failed")
}

pub fn try_encode(data: &[u8], params: Params) -> Result<Vec<u8>, CodecError> {
    let window = params.window_bytes.clamp(MIN_MATCH, MAX_DISTANCE);

    // Each match saves at least one byte, enough for a new literal tag
    // when it splits a literal run. All literals bound the encoded size.
    let tags = data.len().div_ceil(MAX_LITERAL);
    let capacity = data
        .len()
        .checked_add(tags + HEADER_SIZE)
        .ok_or(CodecError::Allocation)?;
    let mut out = Vec::new();
    out.try_reserve_exact(capacity)
        .map_err(|_| CodecError::Allocation)?;
    out.extend_from_slice(MAGIC);
    out.extend_from_slice(&(data.len() as u64).to_le_bytes());

    let mut last: HashMap<u32, usize> = HashMap::new();
    let mut literal_begin = 0usize;
    let mut pos = 0usize;

    while pos < data.len() {
        let mut match_len = 0usize;
        let mut match_dist = 0usize;

        if data.len() - pos >= MIN_MATCH {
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
                remember(&mut last, data, i, window)?;
            }

            pos = end;
            literal_begin = pos;
        } else {
            remember(&mut last, data, pos, window)?;
            pos += 1;

            if pos - literal_begin == MAX_LITERAL {
                flush_literals(data, literal_begin, pos, &mut out);
                literal_begin = pos;
            }
        }
    }

    flush_literals(data, literal_begin, data.len(), &mut out);
    Ok(out)
}

pub fn decode(data: &[u8]) -> Result<Vec<u8>, String> {
    decode_limited(data, DEFAULT_MAX_OUTPUT_SIZE).map_err(|error| error.to_string())
}

/// Validate the full stream before allocating. A limit of zero permits
/// only a valid frame with an empty output.
pub fn decode_limited(data: &[u8], max_output_size: usize) -> Result<Vec<u8>, CodecError> {
    if data.len() < HEADER_SIZE {
        return Err(CodecError::InvalidStream("truncated header"));
    }
    if &data[..4] != MAGIC {
        return Err(CodecError::InvalidStream("bad magic"));
    }

    let mut len_bytes = [0u8; 8];
    len_bytes.copy_from_slice(&data[4..12]);
    let expected_u64 = u64::from_le_bytes(len_bytes);
    let expected = usize::try_from(expected_u64).map_err(|_| CodecError::OutputLimit)?;
    if expected > max_output_size || expected > isize::MAX as usize {
        return Err(CodecError::OutputLimit);
    }

    walk_tokens(data, expected, None)?;
    let mut out = Vec::new();
    out.try_reserve_exact(expected)
        .map_err(|_| CodecError::Allocation)?;
    walk_tokens(data, expected, Some(&mut out))?;
    Ok(out)
}

// Validation and emission use the same token rules.
fn walk_tokens(
    data: &[u8],
    expected: usize,
    mut output: Option<&mut Vec<u8>>,
) -> Result<(), CodecError> {
    let mut produced = 0;
    let mut i = HEADER_SIZE;
    while produced < expected {
        if i >= data.len() {
            return Err(CodecError::InvalidStream("truncated token stream"));
        }

        let tag = data[i];
        i += 1;

        if tag & 0x80 == 0 {
            let len = usize::from(tag) + 1;
            if len > data.len() - i || len > expected - produced {
                return Err(CodecError::InvalidStream("invalid literal run"));
            }
            if let Some(out) = output.as_deref_mut() {
                out.extend_from_slice(&data[i..i + len]);
            }
            i += len;
            produced += len;
        } else {
            let len = usize::from(tag & 0x7f) + MIN_MATCH;
            if data.len() - i < 2 {
                return Err(CodecError::InvalidStream("truncated match"));
            }

            let dist = usize::from(data[i]) | (usize::from(data[i + 1]) << 8);
            i += 2;

            if dist == 0 || dist > produced || len > expected - produced {
                return Err(CodecError::InvalidStream("invalid match"));
            }

            if let Some(out) = output.as_deref_mut() {
                for _ in 0..len {
                    let value = out[out.len() - dist];
                    out.push(value);
                }
            }
            produced += len;
        }
    }

    if i != data.len() {
        return Err(CodecError::InvalidStream("trailing bytes"));
    }

    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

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

    #[test]
    fn output_limits_are_inclusive_and_checked_before_reserving() {
        let data = b"abcdabcd";
        let encoded = try_encode(data, Params::default()).unwrap();
        assert_eq!(decode_limited(&encoded, 8).unwrap(), data);
        assert_eq!(decode_limited(&encoded, 7), Err(CodecError::OutputLimit));
        assert_eq!(decode_limited(&encoded, 0), Err(CodecError::OutputLimit));
        let empty = encode(b"", Params::default());
        assert!(decode_limited(&empty, 0).unwrap().is_empty());

        let mut frame = MAGIC.to_vec();
        frame.extend_from_slice(&(DEFAULT_MAX_OUTPUT_SIZE as u64 + 1).to_le_bytes());
        assert_eq!(decode(&frame).unwrap_err(), "decoded size exceeds limit");
        assert_eq!(
            decode_limited(&frame, DEFAULT_MAX_OUTPUT_SIZE + 1),
            Err(CodecError::InvalidStream("truncated token stream"))
        );
        frame[4..].copy_from_slice(&u64::MAX.to_le_bytes());
        assert_eq!(decode_limited(&frame, usize::MAX), Err(CodecError::OutputLimit));
    }

    #[test]
    fn malformed_tokens_and_trailing_data_are_rejected() {
        let mut frame = MAGIC.to_vec();
        frame.extend_from_slice(&5u64.to_le_bytes());
        for tokens in [
            &[4, b'a'][..],                     // short literal
            &[5, 1, 2, 3, 4, 5, 6],            // literal beyond declared end
            &[0, b'a', 0x80, 1],               // short distance
            &[0, b'a', 0x80, 0, 0],            // zero distance
            &[0, b'a', 0x80, 2, 0],            // before start of output
            &[0, b'a', 0x81, 1, 0],            // match beyond declared end
            &[0, b'a', 0x80, 1, 0, 42],        // trailing data
        ] {
            frame.truncate(HEADER_SIZE);
            frame.extend_from_slice(tokens);
            assert!(decode(&frame).is_err());
        }
        frame.pop();
        assert_eq!(decode(&frame).unwrap(), b"aaaaa");
    }

    #[test]
    fn sliding_index_keeps_only_the_latest_live_positions() {
        let data = b"abcdabcd++abcd::qrstxyzwabcdabcdabcd";
        let mut last = HashMap::new();
        let window = 8;
        for i in 0..=data.len() - MIN_MATCH {
            remember(&mut last, data, i, window).unwrap();
            let expected: HashMap<_, _> = ((i + 1).saturating_sub(window)..=i)
                .map(|p| (key4(data, p), p))
                .collect();
            assert_eq!(last, expected);
            assert!(last.len() <= window);
        }
    }

    #[test]
    fn window_boundary_matches_are_byte_exact() {
        for distance in [65_534usize, 65_535, 65_536, 65_537] {
            let mut data = b"ABCD".to_vec();
            data.resize(distance, b'X');
            data.extend_from_slice(b"ABCD");
            let encoded = try_encode(&data, Params::default()).unwrap();
            if distance <= MAX_DISTANCE {
                let [lo, hi] = (distance as u16).to_le_bytes();
                assert!(encoded.ends_with(&[0x80, lo, hi]));
            } else {
                assert!(encoded.ends_with(b"\x03ABCD"));
            }
            assert_eq!(decode(&encoded).unwrap(), data);
        }
    }
}
