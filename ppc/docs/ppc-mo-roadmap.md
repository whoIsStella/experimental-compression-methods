# PPC-MO research roadmap

## R0: exact structural reference model

- [x] Define MO-Sequential and MO-Split.
- [x] Implement exact small-input forward control.
- [x] Implement exact fixed-anchor middle-out search.
- [x] Implement exact optimal-anchor search.
- [x] Add dependency and structural-parallelism metrics.
- [x] Add exhaustive binary-string sweeps.

## R1: characterize the model

- [x] Complete a bounded binary sweep through length 16 (`k=m=2`), with per-length timings and raw artifacts.
- [x] Save wins and ties; preserve losses in the `k=3,m=2` sensitivity control.
- [x] Find the smallest midpoint failure (`AAAA`) and prove an unbounded unary midpoint-split penalty.
- [x] Measure best-anchor and same-anchor sequential/split gaps.
- [x] Record representative depth extremizers and probe unary/repeated families; global depth optimality remains open.
- [x] State a falsifiable two-frontier family conjecture; general separation bounds remain open.

## R2: heuristic parser

- [ ] Greedy left/right frontier selection.
- [ ] One-step and bounded lookahead.
- [ ] Sampled anchor search.
- [ ] Repetition-density anchor heuristic.
- [ ] Compare heuristic regret against exact search.

## R3: PPC-MO wire format

- [ ] Specify anchor location/length coding.
- [ ] Specify left/right phrase streams.
- [ ] Define literal and match coding.
- [ ] Define deterministic malformed-input behavior.
- [ ] Add versioning and integrity coverage.
- [ ] Prove/reference-test independent MO-Split stream decoding.

## R4: entropy coding

- [ ] Measure token distributions before choosing an entropy coder.
- [ ] Separate side, kind, length, and distance statistics.
- [ ] Implement a real entropy stage only after symbol models are measured.
- [ ] Compare gain against metadata/table overhead.

## R5: performance implementation

- [ ] Fast match finder.
- [ ] Bounded-memory streaming.
- [ ] SIMD match search.
- [ ] Two-thread MO-Split decoder.
- [ ] Multi-core encode experiments.
- [ ] Allocation and cache profiling.

## R6: corpus study

- [ ] Pin public corpus sources and hashes.
- [ ] Add structured/text/source/binary/scientific/repetitive classes.
- [ ] Benchmark PPC1, PPC-MO, zstd, gzip, and LZ4 with pinned configs.
- [ ] Publish raw trial data and machine manifests.
- [ ] Report Pareto frontiers, not a single vanity score.

## R7: theory / prior art

- [ ] Complete a primary-source review of bidirectional macro schemes.
- [ ] Review right-reference LZ variants and random-access LZ families.
- [ ] Review string attractors and related anchor-like structures.
- [ ] Search patents and non-academic implementations.
- [ ] Define notation for the monotone interval restriction.
- [ ] Study complexity of optimal parse and optimal anchor.
- [ ] Study worst-case separation from forward and unrestricted bidirectional parsing.

No novelty language until R7 is complete.
