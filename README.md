# Compression Research

Experimental lossless-compression work with C++ and Rust implementations intended to match, an explicit byte format, a cross-language parity check harness, and a correctness-gated benchmark harness.

The current codec is a **baseline**, not a novelty claim. It exists so future parser, entropy-coding, SIMD, streaming, and parallelization experiments have a trustworthy reference implementation to beat.

## LLM efficiency and token conservation

The [LLM research contract](llm_efficiency/RESEARCH_CONTRACT.md) starts a
separate track on wasted context, cache reuse, and preserved task quality.
Its [first executable control](llm_efficiency/README.md) counts actual
tokenizer tokens and simulates exact prefix reuse across equivalent JSON
histories. These counters do not measure model quality, FLOPs, latency or
energy; the cache-invalidation mechanism is established prior art.

## Main research track: anchor-based compression

The target is a new lossless compression mechanism with measurable size,
speed, and memory benefits. The [research agenda](ppc/docs/compression-research-agenda.md)
defines the next hypothesis and its prior-art boundaries. The first
[byte-codec baseline](ppc/research/results/anchor-baseline-2026-09-26/README.md)
is a negative performance result; it is an experimental control, not the
finished design or a novelty claim.

The central research question is **monotone anchor-based dictionary compression**.

Anchor-based compression starts from a raw anchor interval and grows the decoded region outward. Match sources must already be decoded, so reference cycles are impossible by construction.

Two reference models are being studied:

- **Anchor-Sequential**: either frontier may grow and may reference any byte already inside the decoded interval.
- **Anchor-Split**: left and right streams share the anchor but otherwise remain independent, giving clean two-way structural parallelism.

The exact Python reference implementation is intentionally slow. It exists to find optimal small-input parses, optimal anchors, counterexamples, and ground-truth witnesses before we write fast heuristics.

See:

- [Anchor-based compression model](ppc/docs/anchor-compression-model.md)
- [Experiment program](ppc/docs/anchor-compression-experiments.md)
- [Research roadmap](ppc/docs/anchor-compression-roadmap.md)
- [Resident-cache byte results and scheduling separation](ppc/research/results/resident-cache-v1-2026-09-27/README.md)

## Current milestone: PPC1

PPC1 is a deterministic LZ-style byte format.

- bounded 64 KiB backward window;
- literal runs up to 128 bytes;
- matches from 4 to 131 bytes;
- 16-bit backward distances;
- exact original-size field in the header;
- malformed/truncated stream rejection;
- intended byte-identical C++ and Rust encoders (parity not yet verified);
- C ABI in both implementations.

The C++ and Rust CLIs are intended to produce **the same compressed bytes** for the same input. The CI harness is configured to cross-decode each implementation's output with the other implementation. Rust compilation and cross-language parity remain unverified; the recorded CI runs were blocked before executing their steps.

## Why start with a simple codec?

The original prototype had interesting directions, including anchor-based traversal and an rANS layer, but those pieces were stubs and the decoder did not reconstruct the original byte order.

That is a bad foundation for compression research. Before comparing ratios or speed, the project needs an invariant that never moves:

> decode(encode(x)) == x

The benchmark now treats that as a hard gate. A candidate that fails round-trip verification does not receive a compression score.

## Build

### C++

```bash
cd ppc
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build -j
ctest --test-dir build --output-on-failure
```

CLI:

```bash
./build/ppc c input.bin output.ppc
./build/ppc d output.ppc restored.bin
cmp input.bin restored.bin
```

### Rust

```bash
cd ppc/rust
cargo test --workspace
cargo build --release -p ppc-cli
```

CLI:

```bash
./target/release/ppc-rs c input.bin output.ppc
./target/release/ppc-rs d output.ppc restored.bin
cmp input.bin restored.bin
```

## Benchmarking

Generate a deterministic fixture corpus:

```bash
cd ppc
python3 bench/generate_fixture_corpus.py bench/corpus
```

Build the C++ CLI, then run:

```bash
python3 bench/run.py \
  --corpus bench/corpus \
  --ppc ./build/ppc \
  --outdir out_bench \
  --baselines gzip,zstd
```

The harness records:

- compressed size and ratio;
- encode/decode P50 and P95;
- encode/decode throughput;
- round-trip status;
- gzip/zstd comparison when installed;
- an explicitly labeled **Weissman-style** combined score for ratio/speed exploration.

The Weissman-style score is not treated as a standard compression metric. Ratio, throughput, latency, memory, and correctness remain separate measurements.

## Repository layout

```text
ppc/
  include/ppc/       C ABI
  cpp/               C++ codec + tests
  rust/              Rust codec, CLI, and C ABI
  cli/               C++ CLI
  bench/             reproducible benchmark harness
  docs/              format and research notes
```

## Research directions

The baseline gives us somewhere honest to experiment from:

- better match search and parsing;
- block independence and bounded-memory streaming;
- rANS or another real entropy coder;
- SIMD match finding;
- multithreaded/block-parallel encode and decode;
- dictionary construction;
- corpus-specific parsing policies;
- latency/TTFB measurements for actual streaming implementations;
- perf counters and measured energy;
- Pareto analysis across ratio, throughput, latency, and memory.

The earlier anchor-based parsing idea remains interesting, but it needs an explicit reversible representation and a measured advantage over the forward baseline before it belongs in the codec.

See [format.md](ppc/docs/format.md) and [research-notes.md](ppc/docs/research-notes.md).


## Exact anchor-based research tools

From `ppc/`:

```bash
PYTHONPATH=research python3 -m unittest discover -s research/tests -v
```

Analyze a small slice of a file with exact search:

```bash
PYTHONPATH=research python3 -m anchor_compression.cli \
  path/to/input.bin \
  --offset 0 \
  --length 48 \
  --anchor-length 4
```

Exhaustively enumerate short binary strings:

```bash
PYTHONPATH=research python3 -m anchor_compression.exhaustive \
  --max-length 8 \
  --anchor-length 2 \
  --min-match 2
```

Exact search is a correctness/theory tool. It is not intended for production-size inputs.
