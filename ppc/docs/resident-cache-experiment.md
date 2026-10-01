# Resident-cache model and ACR1 format

The `resident-cache-byte-v1` model measures the encoded-byte effects of anchor
placement and outward scheduling under a hard reference-residency restriction.
It uses exact parsing and the ACR1 diagnostic format. ACR1, ABC1, and the
unit-phrase model are distinct representations with different objectives.

## Rules and objective

Inputs are bytes. Minimum match length is fixed at 4. Literals may be runs.
An anchor of fixed length k starts at a; initial interval is [a,a+k).
At each phrase exactly one frontier extends; every source byte must already
be decoded and resident. With W>=0, the candidate resident set is the union
of the pinned anchor, the first W decoded positions, and the last W decoded
positions. Union coverage, including touching intervals, determines legality.
Reference budget B=k+2W. The unrestricted control uses the full decoded
interval and has no reference-memory bound. No overlapping copies are legal.

The shortest-path objective is the sum of literal/match token bytes plus the
specified header and anchor. Enumerate every legal run length and source;
never equate longest match with minimum byte cost. At fixed n, complete block
size is monotone in payload size, so additive minimization suffices. Equal
costs choose left before right, match before literal, longer before shorter,
then lower encoded source coordinate; best-anchor ties choose smaller a. Secondary
metrics are observations of that deterministic representative, not objectives.

## Diagnostic serialization (ACR1)

The envelope is an experimental accounting/replay instrument, not an extension
of ABC1 or a proposed production format. U denotes canonical unsigned base-128
varint bytes, constrained to uint64. One frame holds exactly one input block:

```
ACR1 | U(n) | U(payload length) | CRC32(input), 4 little-endian bytes | payload
```

Payload mode is one byte:

- 0: raw input, so payload size is 1+n.
- 1: cached anchor; U(a), U(k), U(W), k raw bytes, then tokens.
- 2: unrestricted anchor; identical header, including U(W), to isolate the
  cache penalty under matched accounting; W does not restrict its sources.
- 3: forward rolling control; U(B), then tokens, starting with nothing decoded.
- 4: reverse rolling control; U(B), then tokens, starting with nothing decoded.
- 5: pinned forward control; U(k), U(W), k prefix bytes, then tokens.
- 6: pinned reverse control; U(k), U(W), k suffix bytes, then tokens.

Anchor tokens are U((length<<2)|tag), where tags are left literal 0, right
literal 1, left match 2, right match 3. A literal carries length raw bytes in
ordinary byte order; a match carries U(absolute source position).

Rolling controls omit anchor fields and the unnecessary side bit. Their
tokens are U((length<<1)|kind), kind 0 literal or 1 match, with the same raw
literal bytes or a source field. Forward sources store their absolute position; reverse
sources store the reversed logical start n-(source+length), so the coding
cost equals forward parsing of the reversed input. Anchor modes always use
original-coordinate source positions. Forward retains the last B decoded
positions; reverse retains the first B decoded positions. They get the entire
candidate budget, no pinned seed, and may use arbitrary literal run lengths.
Pinned directional controls retain the k-byte seed plus a 2W-byte active
window, also budget B. They use one-bit tokens and direction-relative sources,
and omit the redundant anchor-position field. Compare against both pinned
and unpinned directional controls to separate seed retention from scheduling.
They intentionally have cheaper direction-specific metadata. Direction is
charged by the distinct one-byte mode, including for reverse decoding.

Every result records forced coded payload/frame cost **and** effective cost
with raw fallback; choose raw on an equal-cost tie. Count magic, size fields,
checksum, cache parameter and all metadata. There is no free external index.
Adaptive and fixed-order anchor schedules use exactly the same accounting.

## Decoding and memory interpretation

Every selected parse is serialized and independently replayed. The replayer
checks residency before copying; it uses its resident dictionary for old
source bytes and only admits new target bytes at a phrase boundary. A full
output array is separately counted as n bytes, and old sink bytes must never
be reread to rebuild a cache. Reference-dictionary position count is measured;
Python objects, temporary metadata, encoded input and output storage are not
included in that count. This is neither a whole-process RSS bound nor a
streaming-output implementation. Reference-position counts do not measure throughput.

## Study domains and controls

The binary study enumerates every string of lengths 4–12 with `k=4`, `W=2`,
and `B=8`. Each string is evaluated at every legal anchor using adaptive,
left-then-right, right-then-left, and unrestricted schedules. Directional
comparators include forward/reverse rolling and pinned-anchor controls at the
same reference budget. Raw fallback is applied to every reported effective
frame cost; ties and losses are included.

A constructed family grid has 17 inputs at each of `W=0,2,4`, with `k=4`
and minimum match length four. The complete family definitions are:

- Unary A^n and period-4 (ABCD)^(n/4), n in {16,32,64}.
- The R1 strings ABBABAAB and ABBABABAAB mapped A->AB, B->CD, each once and
  repeated twice (lengths 16,20,32,40).
- Separated seed: concatenate ABCD followed by eight distinct guard bytes
  128+8i,...,135+8i for i in range(r), r in {2,4} (lengths 24,48).
- Interior seed: distinct bytes 128,...,143, then ABCD twice, then distinct
  bytes 144,...,159 (length 40).
- Distinct-byte controls bytes(range(n)), n in {16,32}.
- Deterministic hash-byte controls, n in {16,32}: first n bytes of
  SHA256(b"resident-cache-byte-v1:" + decimal n). No stochastic seed or tuning.

These are transparent, constructed mechanism probes. They are neither a
representative corpus nor held-out evidence. Threshold and corruption tests
are separate from this grid and do not contribute benchmark win counts.

See the [resident-cache study](../research/results/resident-cache-v1-2026-09-27/README.md)
for measurements, exploratory mirrored cases, and reproduction commands.
