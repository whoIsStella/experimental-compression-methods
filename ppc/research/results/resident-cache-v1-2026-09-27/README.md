# Resident-cache byte experiment: finite checkpoint

Model: `resident-cache-byte-v1`; full rules and frozen domains are in the
[experiment contract](../../../docs/resident-cache-experiment.md). This is
separate from historical R1 and ABC1. All reported sizes are complete ACR1
frames, including metadata, checksums and raw fallback. Minimum match and
anchor length are four bytes. No production efficiency or novelty claim.

## Experiments and negative results

- All 8,176 binary strings of lengths 4–12 at W=2, budget B=8: **zero wins,
  7,406 ties and 770 losses** against the best equal-budget directional
  control. Losses are one or two bytes. Adaptive and best fixed-order costs
  coincide throughout this domain. At n=12, 76 inputs pay a one-byte
  effective cache penalty versus unrestricted parsing; raw fallback conceals
  some larger forced-coded penalties.
- The predetermined 17-input grid at each W=0,2,4 covers **51 cases**.
  Against all four directional controls, W=0 has 0 wins/8 ties/9 losses;
  W=2 has 0/7/10; W=4 has 4/6/7. The largest W=4 gain is three bytes.
  On periodic length-64 data at W=2, the candidate loses by 15 bytes.
- Adaptive scheduling beats the best fixed-order schedule on two cases at
  W=2 by one byte and two cases at W=4 by two/four bytes. The W=2 cases
  still lose to rolling controls: scheduling benefit alone is insufficient.
- Six **exploratory** mirrored-block cases follow a targeted witness. They
  are separately labeled, were not part of the frozen first grid, and are
  not held-out validation. Their losses and raw-fallback ties are retained.

The strongest frozen scheduling witness is the R1 string `ABBABABAAB`, mapped
A→AB and B→CD and repeated twice. At W=4 it uses 32 bytes with adaptive
scheduling, 36 with either best fixed order, 35 with rolling controls, and
38 with pinned directional controls. Its unrestricted cost is 28 bytes.

## Independently checked mirrored witness

Let Xi contain the eight distinct byte values 8(i−1) through 8i−1, for
i=1,2,3, and let A contain 128,129,130,131. The 52-byte input is

```
X3 X2 X1 A X1 X2 X3
```

Use W=8, k=4, B=20. Every input byte is specified by this construction.

| Exact comparator | Forced payload | Effective full frame |
| --- | ---: | ---: |
| Best adaptive anchor | 41 | 51 |
| Best left-then-right anchor | 46 | 56 |
| Best right-then-left anchor | 46 | 56 |
| Forward or reverse rolling | 50 | 60 |
| Forward or reverse pinned | 50 | 60 |
| Unrestricted anchor | 39 | 49 |
| Raw | 53 | 63 |

An explicit central-anchor parse alternates one eight-byte literal block on
the left with its copy on the right, working outwards. Each pair costs 9+2
token bytes; header plus seed costs eight. It uses a block while the opposite
frontier still retains it. This gives payload 8+3×11=41. The best fixed-order
comparison reoptimizes anchor location; comparing only at the central anchor
would exaggerate the gap (its fixed-order payload is 52).

An independent resident-bitmask recurrence enumerated all source positions
and agreed on all **147 anchor/schedule scores**, plus four directional
controls. Adaptive-optimal anchor starts are 12–16, 24 and 32–36; the stable
representative selects 12. LR chooses 36 or 40; RL chooses 8 or 12.
This establishes a finite scheduling separation under the stated model,
not an asymptotic separation, minimal witness, or practical codec advantage.

| Exploratory case | Adaptive | Best fixed | Best directional | Raw |
| --- | ---: | ---: | ---: | ---: |
| q4,r1 | 23 | 23 | 23 | 23 |
| q4,r2 | 31 | 31 | 30 | 31 |
| q4,r3 | 39 | 39 | 39 | 39 |
| q8,r1 | 29 | 29 | 27 | 31 |
| q8,r2 | 40 | 40 | 43 | 47 |
| q8,r3 | 51 | 56 | 60 | 63 |

Here Xi has q distinct bytes, there are r mirrored blocks, and W=q. The
one-byte forced scheduling benefit for q4,r3 disappears after raw fallback.
The q8,r2 advantage is achieved by a fixed schedule, so it does not isolate
adaptive scheduling. The q8,r3 case does.

## Mathematical result and evidence boundary

The [bounded-switch normal form](../../../docs/resident-cache-schedule-lemma.md)
proves that, for W<m and static additive phrase costs, every valid parse has
a same-cost representative with at most 2W+2 frontier switches. Once both
frontiers are strictly farther than W from the pinned anchor, every match
uses only the anchor and the suffix commutes. For W=0, adaptive/LR/RL optima
coincide. An independent reader checked the proof; it is not machine-formalized,
and tightness and novelty remain open. W8,m4 lies outside this narrow-window
lemma, as it must to retain full eight-byte blocks in the moving windows.

The independent test recurrence checks 25,012 forced scores and 4,464
best-anchor choices on its original finite domains. These are distinct from
the artifact audit and mirrored-witness cross-check. The artifact verifier
replays stored frames and recomputes accounting and summaries; it does not
re-solve every optimum. Timing fields include instrumentation and are not
codec throughput benchmarks. Logical reference positions exclude the full
output sink, encoded input, metadata and Python overhead.

At the checkpoint, **61 local research tests pass**. The full artifact audit
passed on **8,227 frozen cases plus six exploratory cases**, replaying all
**90,563 selected frames** and verifying recorded Git source blobs and local
source hashes. Eight intentional corruptions were rejected, and an incomplete
directory failed the full-domain requirement. GitHub CI at the preceding
remote head failed before any job steps because of account billing/spending
limits; that supplies no compiler, test or Rust-parity evidence.

## Reproduction and remaining work

From repository root, with a new output directory:

```bash
PYTHONPATH=ppc/research python -m anchor_compression.cache_experiment --max-length 12 --output-dir /tmp/cache-grid
PYTHONPATH=ppc/research python -m anchor_compression.cache_experiment --families --output-dir /tmp/cache-grid
PYTHONPATH=ppc/research python -m anchor_compression.cache_mirrors --output-dir /tmp/cache-grid
PYTHONPATH=ppc/research python ppc/research/verify_cache_results.py --complete /tmp/cache-grid
PYTHONPATH=ppc/research python -m unittest discover -s ppc/research/tests -v
```

Each summary records generating commit, source hashes, raw compressed-file
hash, exact configuration, input count and elapsed time. Every row includes
input bytes/hash, all anchor profiles, selected frame bytes and costs.
The first grid was generated from `1b84f4b`; mirrors from `4895400`.

The [primary-source audit](../../../docs/resident-cache-prior-art.md) identifies
collisions with optimal LZ coding, cache-aware parsing, external-memory
bidirectional decompression, bounded-access LZ, and persistent dictionaries.
No human-first discovery is established. Efficient parsing, held-out corpora,
overlapping/production controls, runtime and actual memory evidence remain
open. Byte compression is not evidence of reduced LLM token use: that new
research objective needs tokenizer-aware measurement and task-quality checks.
