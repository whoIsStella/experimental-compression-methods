# Compression Research

Experimental lossless-compression work with C++ and Rust implementations intended to match, an explicit byte format, a cross-language parity check harness, and a correctness-gated benchmark harness.

The current codec is a **baseline**, not a novelty claim. It exists so future parser, entropy-coding, SIMD, streaming, and parallelization experiments have a trustworthy reference implementation to beat.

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

The original prototype had interesting directions, including middle-out traversal and an rANS layer, but those pieces were stubs and the decoder did not reconstruct the original byte order.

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

The earlier middle-out parsing idea remains interesting, but it needs an explicit reversible representation and a measured advantage over the forward baseline before it belongs in the codec.

See [format.md](ppc/docs/format.md) and [research-notes.md](ppc/docs/research-notes.md).
