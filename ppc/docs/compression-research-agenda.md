# Compression research agenda

## Status and target

The goal is a useful new lossless compression mechanism, evaluated on encoded
bytes, encode/decode time, and memory. The existing anchor reference model is
an exact structural control. **ABC1 is a measurement instrument, not evidence
of a novel algorithm.** Its midpoint heuristic and unrestricted decoded-block
dictionary do not implement the candidate below.

**Implemented finite-scope hypothesis:** jointly choosing an
anchor and a two-frontier decode schedule can reduce encoded bytes under an
explicit resident-source budget, compared with matched forward and reversed
controls. A useful result must survive metadata costs and practical runtime
comparisons. A negative result is a valid outcome. The
[resident-cache checkpoint](../research/results/resident-cache-v1-2026-09-27/README.md)
now supplies exact byte-cost search, independent replay, finite exhaustive
data, counterexamples, and a scheduling witness. Practical usefulness and
novelty remain unestablished.

Keep the exact phrase oracle, R1 observations, witnesses, and prior-art caveats
unchanged. This experiment introduces a different objective and constraint;
its results must not silently replace or reinterpret those records.

## First measurement: 2026-09-26

The [baseline experiment](../research/results/anchor-baseline-2026-09-26/README.md)
measures six deterministic 64 KiB synthetic inputs with five warmed timing
trials per codec. All 48 codec/input combinations round-trip exactly. Across
the six inputs, the midpoint-anchor baseline produced 140,375 bytes, versus
140,112 for its same-format forward control, 119,541 for native PPC1, and
101,014 for zstd level 1. The anchor baseline saved bytes over its forward
control only on the repetitive and adversarial left/right fixtures; encoding
was slower on every fixture. Zstd level 1 had smaller output and faster encode
and decode on all six.

This is negative evidence for the simple midpoint heuristic, not a rejection
of the separately specified cache-constrained model. Python
versus native timings do not isolate algorithmic complexity. These tiny
synthetic inputs are diagnostic controls, not a held-out public corpus, and
the codecs do not have matched memory/window constraints. Python allocation
measurements omit native allocations and cannot establish a cross-codec
memory ranking. No new compression-superiority claim follows from this run.

The renamed reference and codec suites pass 38 tests, including the unchanged
independent recurrence logic and independent hand-built codec frames. R1
artifact sweeps/audits were not rerun; their recorded evidence is preserved.

## Candidate: deterministic frontier caches

The implemented ACR1 diagnostic accounting is frozen in the
[experiment contract](resident-cache-experiment.md). It charges W and uses
cheaper directional headers/tokens for controls. Its finite evidence is
separate from the earlier ABC1 measurement above. The
[narrow-window lemma](resident-cache-schedule-lemma.md) and
[targeted prior-art audit](resident-cache-prior-art.md) state the current
theory and originality boundaries, including bicriteria cache-aware parsing.

For input `T[0,n)`, fix anchor `A=[a,b)`, length `k=b-a`, and window width `W`.
The decoded interval is initially `[a,b)` and subsequently `[L,R)`. Define
the resident reference positions, before each phrase, by

```
C_A(L,R) = A
           union [L, min(L+W,R))
           union [max(L,R-W), R).
```

A literal run extends one frontier. A match extends one frontier and copies
`T[s,s+length)` without overlap from already decoded bytes. Require the whole
source interval to be covered by `C_A(L,R)` before executing the phrase. A
source cannot cross an evicted gap. Afterwards retain exactly the new cache
set, discarding other reference bytes. The anchor remains pinned.

The union contains at most `k+2W` byte positions. Previously evicted interior
positions cannot re-enter a frontier window as the frontiers move outward;
each new cache is available from the previous cache and newly produced bytes.
Thus the rule needs no hidden rereads of discarded output.

For fixed `A,W`, cache membership depends only on `(L,R)`. With static additive
token costs, the exact small-input problem is therefore a shortest path on
the existing acyclic interval-state graph, using the new legal edges and
weights. Enumerate literal-run lengths and valid matches rather than assuming
the longest match minimizes bytes. Source choice matters because its encoded
position may cost different numbers of bytes.

This state sufficiency does **not** extend automatically to adaptive entropy
models, repeated-distance histories, arbitrary cache replacement, or last-use
eviction. Those choices require additional state or a different proof.

### Memory and output boundaries

The bound is on resident reference bytes. Also measure parser metadata,
compressed input buffering, temporary copy buffers, output storage, and
encoder match-index memory. It is not a whole-process RSS theorem.

Use a seekable output sink or an explicitly separately counted output array:
left and right extensions need not arrive in ordinary file order. A strictly
forward-only output stream can require substantial buffering. Copy in bounded
chunks while preserving source data until the phrase ends; avoid allocating
an additional phrase-sized temporary and calling it bounded memory. State
whether the sink is memory, a file, or another consumer, and charge its I/O.

## Freeze a byte objective before searching

Start with the auditable ABC1 token representation as an experimental cost
model, without claiming it is an efficient final format. Let `U(x)` be the
number of bytes in canonical unsigned base-128 varint encoding. Use the actual
tag mapping: left literal `0`, right literal `1`, left match `2`, right match
`3`, combined as `(length << 2) | tag`.

```
literal token = U((length << 2) | tag) + length
match token   = U((length << 2) | tag) + U(s)
anchor payload = 1 + U(a) + U(k) + k + sum(token costs)
raw payload    = 1 + n
block          = U(n) + U(payload size) + 4 + payload size
```

Here `s` is the absolute, zero-based source position within the block. Charge
the stream magic and total-size field once, checksums and lengths per block,
and every index/checkpoint needed for access. If a bounded-memory format needs
`W` or a new mode identifier in its header, include those bytes before claiming
a saving. Record the minimum match length explicitly; ABC1 uses four, while
historical oracle experiments may use different values.

At a fixed block length, the block overhead is monotone in payload size, so
minimizing the additive anchor payload also minimizes the complete block size.
Compare the result with raw storage, including the raw mode's overhead.
Frontier-relative sources, entropy coding, and separate side streams are
later ablations with independently specified costs, not free improvements
added after observing results.

## Controls and falsification

1. **Correctness:** independently replay serialized tokens, validate source
   residency before every match, verify final bytes, and record peak retained
   positions. Exhaustively cross-check tiny inputs against a separate search.
2. **Equal memory:** compare against forward and reversed parsers using the
   same total `k+2W` resident-byte budget, not a single `W`-byte baseline. Charge
   any pinned seed, reverse-direction metadata, index, and sink buffering.
3. **Isolate the scheduling contribution:** compare prefix/suffix anchors,
   best fixed anchors, fixed `L*R*` and `R*L*` schedules, and adaptive scheduling.
   Include the unrestricted interval model to quantify the cache penalty.
4. **Encoding fairness:** first use matched token costs, then let forward
   controls omit unnecessary direction/anchor fields. Include standard
   overlapping LZ and production codecs at comparable memory/block settings;
   the old no-overlap forward oracle is not a production baseline.
5. **Data:** use unary/periodic strings, random bytes, deliberately placed
   long-range repeats, and held-out text/source/structured-data blocks.
   Account for anchor search and index construction in encode time. Freeze
   corpus hashes, parameters, and hypotheses before selecting examples.
6. **Practical acceptance:** report bytes, encode/decode throughput, peak
   memory, bytes read/written, and, where relevant, region-ready latency.
   Seek a reproducible Pareto improvement; do not infer runtime from phrase
   count, reference depth, or nominal parallel span.

The proposed byte-saving hypothesis fails on a tested domain if savings
vanish with full accounting or against equal-budget forward/reversed controls.
If adaptive scheduling adds no benefit over fixed-order controls, attribute
any remaining gain to seed placement or dictionary selection. Runtime claims
fail if measured overhead removes the claimed speed/efficiency advantage.
Exhaustive tiny-input success is a witness, not proof of broad usefulness;
tiny-input failure alone does not prove impossibility on all inputs.

## Nearby candidates, after the first result

**Two-frontier epochs:** allow both sides to reference only the cache resident
before an epoch, execute the sides independently, then update at a barrier.
Jointly choose epoch extent and anchor to trade bytes against barriers and
span. Compare with independent forward blocks and dependency-restricted LZ;
parallelism by itself is established prior art.

**Workload-constrained anchors:** select bounded independently decodable blocks
and anchors to minimize stored bytes under a region-ready latency budget.
Compare uniform and held-out region queries with ordinary seekable blocks and
access-oriented LZ. Reject explanations based solely on familiar indexing or
free raw seeds.

## Primary-source collision map

This is a targeted research boundary, not an exhaustive novelty or patent
search. Statements below describe the cited work; candidate distinctions
above remain hypotheses.

| Prior work | Established result / collision | Required comparison or boundary |
| --- | --- | --- |
| [Storer and Szymanski, 1982](https://doi.org/10.1145/322344.322346) | Textual substitution and macro schemes predate this project. | Bidirectional references and acyclic copying are not novelty claims. |
| [LZRR, Nishimoto and Tabei, 2022](https://doi.org/10.1016/j.ic.2021.104859); [author code](https://github.com/TNishimoto/lzrr) | Practical right-reference parsing with a phrase-count guarantee relative to LZ77. | Compare an auditable bidirectional parser. The author's documented 16-byte-per-factor output is not an optimized codec-byte baseline. |
| [Bidirectional Text Compression in External Memory, ESA 2019](https://drops.dagstuhl.de/entities/document/10.4230/LIPIcs.ESA.2019.41) | External-memory bidirectional compression and decompression already exist; experiments include 128 GiB inputs using 16 GiB RAM. | Limited RAM alone is not a distinction; charge external I/O and compare the actual memory model. |
| [BAT-LZ, CPM 2024](https://arxiv.org/html/2403.09893v2); [author code](https://github.com/fmasillo/BAT-LZ) | Parsing constrains reference-chain access cost and selects sources to improve compression within that bound. | A depth/access budget alone is established. Compare the different resident-cache constraint explicitly. |
| [Height-bounded Lempel-Ziv encodings, 2024](https://arxiv.org/abs/2403.08209) | Bounds the implicit reference-forest height; gives a linear-time greedy construction over constant alphabets. | Include a strong bounded-access control before any random-access superiority claim. |
| [Bounded-access LZ complexity, 2024](https://arxiv.org/abs/2403.15871) | Optimal constant-access-bound parsing is NP-hard and APX-hard in its specified model. | Do not promise a general efficient exact optimizer; these bounds do not automatically transfer to our different constraint. |
| [Massively-Parallel Lossless Data Decompression, 2016](https://arxiv.org/abs/1606.00519); [author PDF](https://www.kaldewey.com/pubs/Compression__ICPP16.pdf) | Gompresso uses independent blocks and dependency-aware compression for parallel decompression. | Compare the epoch candidate against existing block/dependency designs. |
| [LZ-End, Kreft and Navarro, 2013](https://doi.org/10.1016/j.tcs.2012.02.006) | Compression with efficient extraction predates anchor-first access. | Anchor-ready bytes are not automatically superior arbitrary-region access. |
| [ReLZ, Kosolobov et al., 2020](https://arxiv.org/abs/1903.01909) | Uses a bounded reference for relative parsing, then parses the phrase sequence at a second level. | A small sampled dictionary or staged parser alone is not a distinction. |
| [Approximate LZ77 precompression, Dinklage, SEA 2026](https://drops.dagstuhl.de/entities/document/10.4230/LIPIcs.SEA.2026.16) | Parallel approximate parsing captures long-range repetitions before a standard compressor handles remaining redundancy. | Compare current practical pipelines before attributing gains to a new preprocessing stage. |
| [Zstd seekable format](https://github.com/facebook/zstd/blob/dev/contrib/seekable_format/README.md) | Independent frames plus a seek table permit bounded extra decoding for a requested region. | Block independence and indexing alone do not distinguish an anchor-based codec. |

Every valid interval parse is a valid bidirectional macro scheme. Consequently,
under identical phrase rules and costs, the restricted interval optimum cannot
beat the unrestricted bidirectional optimum. A contribution could instead be
a better practical parse, cheaper representation, or a demonstrated joint
memory/latency/size tradeoff. No reviewed source establishes that the proposed
combination is new, and absence of a matching result in this targeted search
does not establish novelty. Broader algorithm, implementation, and patent
prior-art work remains open.
