# Resident-cache byte experiment: frozen first contract

This is a new, separately versioned research model, `resident-cache-byte-v1`.
It does not modify the historical R1 unit-phrase model or the ABC1 baseline.
The goal of this first experiment is to determine whether anchor placement and
adaptive outward scheduling save fully accounted bytes under the proposed
reference-residency restriction. No heuristic or production codec is claimed.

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

## Controls and evidence

Compare all legal anchors under adaptive, left-then-right, right-then-left,
and unrestricted adaptive parsing; retain prefix, floor-midpoint and suffix
costs. Fixed-order schedules complete the first side before using the other.
Compare best candidate against the better of exact forward/reverse rolling
controls at B, and retain both controls separately. Raw fallback can erase a
coded advantage and must be reported rather than hidden.

Primary domain, fixed before results: every binary string of lengths 4–12,
k=4, W=2 (B=8). This is principally a correctness/negative-control gate: candidate headers
make savings implausible this short, so longer probes are required to test
the mechanism. It is not held-out real-world validation: the previous R1 binary corpus has already been inspected.
Additional deterministic families and parameter grids must be listed before
execution; keep them separate from exhaustive counts. No parameter selection
based on the largest observed gain. Record all losses and ties.

Every selected parse is serialized and independently replayed. The replayer
checks residency before copying; it uses its resident dictionary for old
source bytes and only admits new target bytes at a phrase boundary. A full
output array is separately counted as n bytes, and old sink bytes must never
be reread to rebuild a cache. Reference-dictionary position count is measured;
Python objects, temporary metadata, encoded input and output storage are not
included in that count. This is neither a whole-process RSS bound nor a
streaming-output implementation. No throughput claim will follow from it.

Independent tiny-input search must explicitly enumerate sources and track
resident bytes rather than call the construction's transition helper. Boundary
checks include adjacent cache intervals, evicted gaps, W=0, raw fallback,
canonical varints, metadata thresholds and malformed frames. The historical
oracle and existing codec tests must continue to pass.

Stop this stage after reproducible exhaustive results, a small diagnostic
family grid, independent agreement and documented counterexamples. Larger
corpora, a fast matcher, heuristics, source-offset alternatives and entropy
coding are later experiments. A null or negative result is sufficient closure.

## Predetermined longer diagnostics

Freeze this finite grid before its first run: k=4 and W in {0,2,4} (B in
{4,8,12}), minimum match 4, every legal anchor, all schedules and controls.
It contains 17 inputs at each W, 51 configuration/input cases:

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
