# PPC-MO experiment program

The goal is not "beat zstd."

The research question is:

> Can a monotone outward-growing dictionary parse create a useful new tradeoff between compressed size, dependency structure, early region availability, and parallel decode?

## Hypotheses

### H1: a non-prefix anchor can strictly improve the structural parse

For anchor lengths no larger than the minimum match length, the prefix-simulation lemma gives

\[
C^*_{MO,k}(T) \le C_F(T).
\]

So "not worse than forward" is not an empirical hypothesis in this structural model.

The empirical question is whether allowing a non-prefix anchor produces a **strict reduction**:

\[
C^*_{MO,k}(T) < C_F(T).
\]

Measure the frequency and magnitude of strict improvements, and retain the smallest witness strings. Also report the prefix-anchor parse separately so the gain from anchor placement is visible.

### H2: anchor choice matters

The midpoint is not always the best anchor.

Measure

\[
\Delta_A
=
C_{MO}(T,A_{mid})
-
C^*_{MO,k}(T).
\]

The exact small-input sweep should produce concrete witness strings whenever \(\Delta_A>0\).

### H3: clean parallelism has a measurable structural price

Compare MO-Sequential with MO-Split using the same anchor length.

Measure:

- phrase-equivalent count;
- reference depth;
- idealized parallel phrase span.

The difference between sequential and split models estimates the structural cost of requiring independently decodable frontier streams.

### H4: cheap anchor heuristics can approximate exact anchor search

Candidate heuristics, to be tested only after exact ground truth exists:

- midpoint;
- sampled minimum estimated parse cost;
- high local repetition score;
- suffix-array / repeated-substring density;
- small attractor-inspired candidate sets.

Report regret relative to exact best anchor on small inputs.

### H5: middle-out may improve time-to-region even without improving ratio

A middle-out stream makes its anchor available first by construction.

Future wire-format experiments should measure:

- time to anchor;
- time to a requested region;
- time to 25%, 50%, 75%, and 100% decoded coverage.

Compare against forward and block-independent baselines.

## Primary structural metrics

Before a wire format exists:

- phrase-equivalent count;
- literals versus matches;
- optimal anchor position;
- midpoint-anchor regret;
- reference depth;
- frontier switches for MO-Sequential;
- idealized parallel phrase span for MO-Split.

After a wire format exists:

- compressed bytes;
- bits per input byte;
- encode throughput;
- decode throughput;
- latency distribution;
- peak memory;
- time-to-region;
- corruption containment;
- measured parallel speedup.

## Controls

Structural:

- exact forward no-overlap reference parse;
- greedy/production PPC1 once comparable instrumentation exists.

Production compressors:

- zstd;
- gzip;
- LZ4 for the speed-oriented control;
- additional codecs only when configuration and version are pinned.

Bidirectional prior art should be compared where an auditable implementation is available. Do not silently reimplement a paper and call the result equivalent.

## Corpora

Use multiple classes because a middle-out advantage, if one exists, is likely distribution-dependent:

- highly repetitive synthetic strings;
- adversarial strings from exhaustive search;
- structured text / JSON-like data;
- source code;
- binary executables;
- scientific numeric data;
- standard public compression corpora;
- large repetitive corpora.

Every benchmark result must record exact corpus identity and hashes.

## Exact-search lane

The exhaustive Python reference model is limited to small strings.

Use it to:

1. enumerate all binary strings up to feasible length;
2. compare forward, MO-Sequential, and MO-Split;
3. collect best/worst witnesses;
4. test midpoint versus optimal anchors;
5. generate conjectures before writing optimized code.

Do not extrapolate small-binary-string results directly to real corpora.

## Heuristic lane

Only after exact-search ground truth:

1. implement a greedy frontier parser;
2. implement anchor heuristics;
3. measure regret on small inputs where the optimum is known;
4. scale the best heuristics to real corpora.

A fast heuristic does not replace the exact oracle.

## Parallel lane

For MO-Split:

1. write a reference wire representation with anchor + two streams;
2. verify independent cross-order decoding;
3. implement two-thread decode;
4. measure speedup versus sequential decoding;
5. separate scheduler/thread overhead from actual dependency benefit.

Later experiments can explore more than two independently decodable regions, but that is a different model and should not be folded into PPC-MO silently.

## Falsification criteria

The project should be willing to conclude that a hypothesis failed.

Examples:

- if optimal anchors rarely beat the midpoint, stop spending complexity on anchor search;
- if MO-Split loses substantial ratio without measured parallel benefit, drop it;
- if time-to-region is not useful on realistic consumers, do not market it as an advantage;
- if middle-out never produces a competitive point on the ratio/latency/parallelism frontier, publish that result honestly.

## Reproducibility

For performance runs record:

- commit SHA;
- compiler and flags;
- codec versions/configuration;
- CPU/GPU model;
- core/thread count and affinity;
- OS/kernel;
- corpus hashes;
- warmup policy;
- trial count;
- raw per-trial measurements.

Report raw metrics before composite scores.
