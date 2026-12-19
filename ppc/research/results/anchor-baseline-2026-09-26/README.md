# Anchor codec falsification baseline — 2026-09-26

This is a working prototype and a negative performance result, not a new compression breakthrough. On all six small synthetic classes, zstd-1 produced fewer encoded bytes and encoded and decoded faster than the Python anchor prototype. The same-format forward-only ablation also encoded faster on every class.

The anchor strategy reduced encoded size relative to the forward ablation for repetition (1,255 versus 1,575 bytes, 20.3%) and the adversarial left/right fixture (23,782 versus 24,565 bytes, 3.2%). It increased size for source text, structured records and mixed content, and tied on random data. Those isolated gains do not establish representative workload value.

All 48 codec/corpus results passed byte-for-byte round trips, including every timing trial and separate memory measurement. Six deterministic 65,536-byte classes use seed 20260926. Timings below are in-process medians of five trials after one warmup; throughput uses original input bytes. All serialized framing is counted.

| Corpus | Anchor bytes | Forward bytes | PPC1 bytes | zstd-1 bytes | Anchor encode/decode MiB/s | zstd-1 encode/decode MiB/s |
|---|---:|---:|---:|---:|---:|---:|
| source_text | 7,813 | 7,488 | 4,897 | 3,145 | 2.33 / 32.77 | 1608.01 / 2891.78 |
| structured_records | 16,377 | 15,536 | 14,092 | 7,547 | 1.91 / 16.44 | 743.02 / 1632.41 |
| repetition | 1,255 | 1,575 | 1,607 | 114 | 1.60 / 477.66 | 4230.69 / 4660.70 |
| random | 65,615 | 65,615 | 66,060 | 65,546 | 1.24 / 1617.54 | 3531.67 / 6460.62 |
| adversarial_left_right | 23,782 | 24,565 | 10,323 | 3,990 | 1.47 / 12.22 | 1167.57 / 2138.65 |
| mixed | 25,533 | 25,333 | 22,562 | 20,672 | 1.80 / 36.63 | 981.22 / 3305.48 |

`results.json` preserves every trial, gzip-6, zlib-1/6 and zstd-1/3 results, Python allocation peaks, environment, corpus hashes and source hashes. Python `tracemalloc` misses unregistered native allocations, so these peaks cannot support total-memory superiority across implementations. Timings compare Python and native implementations, not algorithmic complexity; very short native timings are noisy. The reported Pareto ordering is descriptive, not a statistical claim.

PPC1 uses the unchanged C++ reference with its default window, built with `g++ -O3 -std=c++17 -shared -fPIC`. The temporary ctypes binding copies the returned output; these costs are included. Native allocations are not measured by Python tracing. No PPC1 production code or PR #1 state changed.

Reproduce from the repository root with the new prototype and optional `zstandard` Python module installed:

```bash
python -m ppc.research.anchor_compression.benchmark --size 65536 --warmups 1 --trials 5 --ppc1-source-root ppc --output ppc/research/results/anchor-baseline-2026-09-26/results.json
```

The script regenerates `results.json` and a full `results.md`; wall-clock timings vary. The six generated corpus hashes and deterministic encoded sizes must match. `--ppc1-source-root ppc` builds only in a temporary directory and leaves the reference source unchanged. Missing optional dependencies are recorded as skipped comparisons.

Provenance: upstream baseline `abb15237f8d218f3fc53e4550c44e10875ba3bb2` in `whoIsStella/compress_research`; modified working tree, not yet published at measurement. Local git history is a materialized subset rather than a full upstream checkout. The source SHA256 entries in `results.json` identify the measured files; the upstream baseline alone does not contain this prototype.

This experiment does not alter the exact oracle, R1 evidence or prior-art conclusions. Further work should justify a distinct mechanism and evaluate realistic held-out corpora before performance or novelty claims.
