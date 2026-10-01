# Anchor placement and the cost of independent frontiers

## Abstract

This study compares two monotone anchor-based dictionary models on every binary
string of lengths 2–16, with smaller anchor-length sensitivity sweeps. Optimal
anchor selection can reduce phrase count, but independent left/right decoding
can increase it. Negative controls distinguish anchor effects from direction
selection, and a fixed-field sensitivity analysis shows that metadata can erase
a structural gain. Phrase counts do not establish compressed size or speed.

## Methods

The [reference model](anchor-compression-model.md) charges each raw anchor byte
and extension phrase one unit. Match sources are fully decoded before use;
overlapping copies are excluded. Breadth-first search minimizes phrase count
for every legal anchor. The primary parameters are anchor length `k=2` and
minimum match length `m=2`, with no maximum match length.

Comparators are forward parsing, reverse-forward parsing, midpoint anchors,
and independent split-frontier parsing. Depth and frontier-switch counts refer
to deterministic representative paths, not optima over every tied parse.
The [datasets and reproduction commands](../research/results/README.md) include
complete cost profiles, histograms, lexicographic witnesses, and source hashes.
An independent explicit-source recurrence and reversal/complement controls are
available in the accompanying test and analysis code.

## Exhaustive coverage and raw cost results

All 131,068 binary strings at lengths 2–16 were enumerated for `k=m=2`.
No symmetry reduction was used. Supplementary sweeps cover all 2,046 strings
at lengths 1–10 for `k=1,m=2`, and all 2,040 strings at lengths 3–10 for
`k=3,m=2`. Run times include instrumentation and I/O, so they are not codec throughput measurements.

S = Anchor-Sequential, P = Anchor-Split. All losses are zero in this `k=m=2` table.
The maximum gains are `C_F-C*`; the gap is `C*_P-C*_S`. Prefix gains equal
forward gains here by the model property.

| n | Strings | S wins | S ties | P wins | P ties | Max S gain | Max P gain | Max P−S |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 2 | 4 | 0 | 4 | 0 | 4 | 0 | 0 | 0 |
| 3 | 8 | 0 | 8 | 0 | 8 | 0 | 0 | 0 |
| 4 | 16 | 0 | 16 | 0 | 16 | 0 | 0 | 0 |
| 5 | 32 | 0 | 32 | 0 | 32 | 0 | 0 | 0 |
| 6 | 64 | 2 | 62 | 2 | 62 | 1 | 1 | 0 |
| 7 | 128 | 12 | 116 | 12 | 116 | 1 | 1 | 0 |
| 8 | 256 | 36 | 220 | 34 | 222 | 1 | 1 | 1 |
| 9 | 512 | 114 | 398 | 94 | 418 | 1 | 1 | 1 |
| 10 | 1024 | 258 | 766 | 204 | 820 | 2 | 2 | 1 |
| 11 | 2048 | 628 | 1420 | 474 | 1574 | 2 | 2 | 1 |
| 12 | 4096 | 1420 | 2676 | 1012 | 3084 | 2 | 2 | 1 |
| 13 | 8192 | 3210 | 4982 | 2206 | 5986 | 3 | 2 | 2 |
| 14 | 16384 | 6956 | 9428 | 4444 | 11940 | 3 | 3 | 2 |
| 15 | 32768 | 15080 | 17688 | 9336 | 23432 | 3 | 3 | 2 |
| 16 | 65536 | 32072 | 33464 | 18870 | 46666 | 3 | 3 | 2 |

## Representative dependency and anchor metrics

Each entry is the maximum at that input length among the selected best-cost
representatives. The extrema in a row need not occur on the same string.
Regret uses the floor midpoint `(n-k)//2`. Full distributions and witnesses,
including fixed-anchor extrema, are in the machine-readable summaries.

| n | S midpoint regret | P midpoint regret | S depth | P depth | S switches | P work/span |
|---:|---:|---:|---:|---:|---:|---:|
| 2 | 0 | 0 | 0 | 0 | 0 | 1 |
| 3 | 0 | 0 | 0 | 0 | 0 | 1 |
| 4 | 1 | 1 | 1 | 1 | 0 | 4/3 |
| 5 | 1 | 1 | 1 | 1 | 0 | 4/3 |
| 6 | 1 | 2 | 2 | 2 | 0 | 3/2 |
| 7 | 1 | 2 | 2 | 2 | 1 | 3/2 |
| 8 | 1 | 3 | 3 | 2 | 1 | 3/2 |
| 9 | 1 | 3 | 3 | 3 | 3 | 8/5 |
| 10 | 1 | 4 | 4 | 3 | 4 | 8/5 |
| 11 | 1 | 4 | 4 | 4 | 4 | 8/5 |
| 12 | 2 | 5 | 5 | 4 | 4 | 8/5 |
| 13 | 2 | 5 | 5 | 5 | 4 | 8/5 |
| 14 | 2 | 5 | 5 | 5 | 5 | 5/3 |
| 15 | 2 | 6 | 6 | 5 | 5 | 5/3 |
| 16 | 2 | 6 | 6 | 6 | 5 | 5/3 |

Across all lengths, the best-anchor split penalty reaches 2; at a fixed shared
anchor it reaches 6. Selected-parse depth reaches 6 in each model. Selected
sequential switches reach 5, versus 7 among the fixed-anchor representatives.
The maximum selected split work/span is 5/3, an idealized structural ratio.
These maxima are observations under the deterministic representative policy.

At length 16, 16,298 sequential parses and 564 split parses strictly beat the
better of forward and reverse-forward. Among the 18,870 split wins over
forward alone, 6,406 selected parses use two nonempty streams and 12,464 use
only one. Thus the headline forward win count substantially overstates the
number demonstrating a benefit beyond direction selection. These are joint
raw counts, not a composite score.


## Minimal witnesses and mechanisms

All following minimality statements concern binary strings, `k=m=2`, no
maximum match, ordered first by length and then lexicographically.

- `AAAA` (length 4): smallest midpoint failure. Prefix/best sequential cost
  is 3; midpoint cost is 4. The midpoint leaves one byte on either side,
  fragmenting a two-byte match into two literals. `AABAAB` remains a useful
  existing regression but is not minimal.
- `ABBABA` (length 6): first forward improvement, `5 -> 4` in both models.
  **Important control:** reverse-forward cost is also 4. This example alone
  does not establish an advantage beyond choosing a decoding direction.
- `ABBABAAB` (length 8): first best-anchor split penalty and first sequential
  improvement over **both** forward directions: forward/reverse 6,
  sequential 5, split 6. Anchor `[4,6)` is `BA`. Copy `[4,6)` to `[2,4)`,
  then `[3,5)` to `[0,2)`, then `[0,2)` to `[6,8)`. Every source is already
  decoded. The final rightward copy depends on left output, explaining the
  split restriction's cost. The selected sequential chain has depth 3;
  split's selected parse has depth 1 and structural work/span `6/4`.
- `AABBABAABA` (length 10): first two-phrase sequential gain, `7 -> 5`.
  `ABAAAABAAB` is the first two-phrase split gain at the same length.
- `ABBABABAAB` (length 10): first split improvement over both directions,
  `7 -> 6`, with anchor `[4,6)` and two matches on each side; split work/span
  is `6/4`. Each side independently builds `BA`, then `AB`, from the seed.
- `ABAAAABBABAAB` (length 13): first three-phrase sequential gain.
  `ABBAAAABBAABAB` (length 14): first three-phrase split gain.
- `AABBABAABAAAB` (length 13): first best-anchor split-minus-sequential gap 2.
- `AAAAABBABBABAAB` (length 15): selected sequential parse costs 8 with
  reference depth 6; selected split costs 9 with depth 1. This is a witnessed
  cost/depth tradeoff, not a depth-optimality result. Conversely, the first
  three-phrase split gain `ABBAAAABBAABAB` selects a one-sided parse with
  structural parallelism 1. Phrase savings do not imply useful parallel work.

Full traces and every observed gain's first witness are retained in the
artifacts; maxima for individual lengths should not be mistaken for global
minimality. Best-anchor comparisons allow the two models to choose different
anchors. The separate `max_fixed_anchor_split_gap` metric compares them at
identical anchors.

## Families and negative controls

**Proved model properties:** [model sections 12–13](anchor-compression-model.md) give direct
proofs of sequential anchor-length invariance for `k<=m` and unary doubling
costs. In particular, for `A^(2^q)`, `q>=2`, midpoint split regret is `q-1`,
unbounded. Every cost-optimal split parse there has structural parallelism 1.
These arguments are not machine-formalized. Tests check the unary fixed-anchor
formula for every anchor through length 20 and the power-of-two consequences
through length 32. Raw unary probes cover lengths 2–33.

**Exact finite family evidence:** for

```
T_r = ABB (AB)^r AAB,  r in {1,...,24,31,32,33}
```

sequential beats both forward directions by one phrase throughout. Split ties
sequential exactly at `r=2,4,8,16,32`, and costs one more at every other tested
parameter. Reversal of this family is its alphabet complement, so its two
forward costs necessarily agree. This family exposes the difference between
reusing an opposite-side dictionary and independently rebuilding the seed.

**Falsifiable conjecture C1 (unproved):** for every integer `r>=1`,

```
C_F(T_r) = 5 + ceil(log2(r+1))
C*_Seq,2(T_r) = 4 + ceil(log2(r+1))
C*_Split,2(T_r) = C*_Seq,2(T_r)  if r is a power of two >= 2,
                  C*_Seq,2(T_r) + 1 otherwise.
```

Evidence is limited to the 27 exact probes (lengths 8–54 and 68,70,72); these observations do not supply the lower bounds required for a proof. No general worst-case forward/seq or seq/split
separation bound is inferred from the finite maxima.

**Negative family results:** repeating the original witness as `(ABBABA)^r`
for `r=1..8` preserves a one-phrase gain but does not amplify it. Alternating
`(AB)^r`, `r=2..16`, mirrored `(AB)^r(BA)^r`, `r=1..8`, and the interior-seed
control `AAB(ABA)^r`, `r=1..12`, produce no strict gain over forward in either
model. Repetition, an interior seed, or mirror structure alone is not a
sufficient explanation for a benefit. These are finite observations, not
universal claims about those families.

**Falsified exact anchor rule:** restricting anchors to those whose length-2
substring has maximum occurrence count (including overlaps) can exclude all
optimal anchors. Earliest failures: `AAABAABA` for sequential (length 8),
`ABAAAAB` for split (length 7). The artifact counts whether *any* top-frequency
anchor is optimal; this is optimistic candidate-set coverage, not measured
accuracy of a tie-breaking heuristic. No heuristic parser was implemented.

## Anchor and metadata sensitivity

The `k=1,m=2` sweep through length 10 agrees with `k=2` on sequential cost,
as the anchor-length property predicts. Split differs on exactly two length-10
strings: `ABBABABAAB` and its complement, costing 7 rather than 6. With
`k=3,m=2`, dominance is no longer guaranteed: at length 4 there are four
losses in each model, including `AAAA` (forward 3, anchor-based 4). Both control
sweeps preserve losses and all anchor profiles.

Under the explicitly documented fixed-field bit sensitivity,
`AAAAABBBABABA` (length 13) is the first sequential strict saving erased by
metadata: structural `10 -> 9`, but both selected parses cost 90 bits.
The added side/anchor fields consume the saving. This is a sensitivity
counterexample, not a minimum-bit parsing result or a proposed wire format.
Eight-bit literal symbols were chosen despite the binary corpus because the
reference input alphabet consists of bytes. Other literal/metadata coding
assumptions can change the result; no structural-to-byte equivalence follows.


## Discussion

The binary domains provide exact finite comparisons under the stated model.
They do not establish behavior on representative text, binaries, or other
alphabets. The model permits arbitrarily long nonoverlapping matches, and its
unit cost omits wire-format and decoder overhead. General separation bounds
and the displayed family conjecture are open mathematical questions.

Bidirectional references and dictionary compression have substantial
[prior literature](related-work.md); these results do not establish novelty.
