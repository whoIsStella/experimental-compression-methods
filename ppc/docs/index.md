# Compression research guide

This collection studies how dictionary references can grow outward from an
anchor, how independent frontiers change the parse, and how a fixed resident
source budget affects encoded bytes. The implementations and datasets support
three distinct questions.

| Question | Model or implementation | Study and data |
| --- | --- | --- |
| How does anchor placement change optimal phrase count? | [Anchor-Sequential and Anchor-Split](anchor-compression-model.md) | [Phrase-count study](anchor-phrase-study.md), [datasets](../research/results/README.md) |
| Does a greedy outward byte codec outperform a forward control? | ABC1 Python codec | [Synthetic benchmark and raw measurements](../research/results/anchor-baseline-2026-09-26/README.md) |
| Can adaptive scheduling reduce complete frame cost with limited resident sources? | [ACR1 model and format](resident-cache-experiment.md) | [Resident-cache study and datasets](../research/results/resident-cache-v1-2026-09-27/README.md) |

## Mathematical results and literature

The [anchor model](anchor-compression-model.md) includes prefix-simulation,
anchor-length invariance, and unary-family arguments. The
[bounded-switch proof](resident-cache-schedule-lemma.md) applies when `W<m`
and costs are static and additive. These are written proofs, not
machine-checked theorems, and their statements do not establish originality.
The [related-papers guide](related-work.md) covers the relevant compression
literature and explains why phrase count, bytes, time, and memory remain
separate measurements.

## Using the software

The [tool guide](../research/README.md) explains exact analysis, ABC1 encoding,
cache experiments, benchmark reproduction, and dataset checks. Python 3.11+
is sufficient for the exact models; optional benchmark dependencies enable
additional comparators.

The native C++ and Rust implementations provide the [PPC1 format](format.md),
a deterministic lossless baseline with a backward window of at most 65,535
bytes, literal runs of 1–128 bytes, and matches of 4–131 bytes. Build and CLI
commands are in the repository README. Both implementations hold the entire
input and output in memory. PPC1 has no checksum. The default decoded-output
limit is 256 MiB. See [decoder limits and interface behavior](format.md#decoder-limits).

## Interpreting the studies

The phrase-count corpus is exhaustive only within its declared finite binary
domains. Its dependency measures are properties of selected representatives,
not global optima over every tied parse. The byte-codec study uses synthetic
classes and compares Python with native implementations. The resident-cache
model counts logical reference positions separately from input, output,
metadata, and language-runtime overhead.

Consequently, these studies do not show a general-purpose compression advantage,
novelty, lower whole-process memory, or reduced model inference cost. Losses,
ties, counterexamples, and comparison methods are part of the scientific data.
