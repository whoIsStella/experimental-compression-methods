# Compression research tools

The `anchor_compression` package supplies exact phrase and byte-cost models,
an experimental byte codec, corpus benchmarks, and dataset checkers. Requires
Python 3.11+. The reference algorithms use the standard library; the optional
`zstandard` package enables zstd comparisons in the Python benchmark.

Run commands below from the repository root. Use fresh output directories for
experiments; characterization and cache sweeps refuse to overwrite completed
results. The ABC1 benchmark requires unused JSON and Markdown output paths.

## Exact phrase models

```sh
PYTHONPATH=ppc/research python3 -m anchor_compression.cli input.bin \
  --offset 0 --length 24 --anchor-length 2 --min-match 2
PYTHONPATH=ppc/research python3 -m anchor_compression.exhaustive \
  --max-length 7 --anchor-length 2 --min-match 2 \
  --output /tmp/anchor-exhaustive.json
```

The file command reads only the requested slice and reports forward, midpoint,
and best-anchor parses for sequential and split models. Empty slices and
oversized anchors are rejected. Phrase counts and dependency metrics follow
the [structural model](../docs/anchor-compression-model.md); they are not bytes
or measured speedups. Exact search has no universal practical input threshold.
Start small, and reduce the slice or enumeration bound if a run is expensive.

## ABC1 byte codec

With `ppc/research` on `PYTHONPATH`:

```python
from anchor_compression.codec import compress, decompress

data = b"abracadabra" * 100
encoded = compress(data, strategy="anchor")
assert decompress(encoded) == data
forward = compress(data, strategy="forward")
assert decompress(forward) == data
```

ABC1 has independently framed blocks, raw fallback, and CRC32. Block size is
1–65,536 bytes; `max_candidates` is 1–64 and `max_match` is 4–65,536. The
`decompress` output cap defaults to 256 MiB and can be supplied explicitly with
`max_output_size`. Input and output are complete buffers, so bounded block
matching does not imply bounded total memory. CRC32 detects accidental
corruption and does not authenticate input.

To compare actual serialized size and timings across six synthetic classes:

```sh
python3 -m ppc.research.anchor_compression.benchmark \
  --size 65536 --warmups 1 --trials 5 --ppc1-source-root ppc \
  --output /tmp/anchor-benchmark/results.json
```

A C++ compiler enables PPC1 comparison; `zstandard` enables zstd. Missing
comparators are reported, not replaced by invented measurements. The
[benchmark study](results/anchor-baseline-2026-09-26/README.md) retains its
negative findings and explains timing and memory limitations.

Add `--schedule-controls` to the same command to include `reverse`,
`left-first` and `right-first`. Reverse starts from a suffix seed. The
two fixed orders keep the midpoint seed and finish one side at a time.
All five ABC1 strategies use the original framing, literal and match prices,
and raw fallback. The report includes total encoded bytes for each codec.

## Native PPC1 benchmark

After building the C++ CLI, generate a corpus and run the subprocess benchmark:

```sh
python3 ppc/bench/generate_fixture_corpus.py /tmp/ppc-corpus
python3 ppc/bench/run.py --corpus /tmp/ppc-corpus --ppc ppc/build/ppc \
  --outdir /tmp/ppc-benchmark --baselines gzip,zstd
```

This harness uses only the Python standard library. Installed `gzip` and `zstd`
executables provide optional comparisons. The candidate and baselines must
round-trip before receiving scores. Outputs include per-file metrics and a
JSON summary; subprocess overhead remains part of measured time. An equivalent
Make entry point is `make -C ppc -f bench/Makefile bench CORPUS=/tmp/ppc-corpus
OUT=/tmp/ppc-benchmark` (on one command line).

Every warmup and measured encode uses a new output path. The harness compares
encoded bytes and decodes each trial before accepting it. In schema 2,
`corpus_ratio` divides total input bytes by total encoded bytes. `mean_ratio`
weights files equally. Latency and throughput percentiles are calculated from
their respective samples. Check `skipped_baselines` before interpreting results.
Use a fresh output directory to retain previous metrics and summaries.

Run the boundary and file-handling checks after building both CLIs.

```sh
export PPC_CPP="$PWD/ppc/build/ppc"
export PPC_RUST="$PWD/ppc/rust/target/release/ppc-rs"
python3 -m unittest discover -s ppc/bench -v
python3 ppc/bench/check_parity.py --cpp "$PPC_CPP" --rust "$PPC_RUST"
```

## Resident-cache byte model

```sh
PYTHONPATH=ppc/research python3 -m anchor_compression.cache_experiment \
  --max-length 7 --output-dir /tmp/cache-small
```

The exact parser uses the [ACR1 format and residency rule](../docs/resident-cache-experiment.md).
Unlike the unit-phrase model, its objective includes encoded headers, seed,
tokens, checksum, and raw fallback. Logical resident reference bytes exclude
the input, output sink, metadata, and Python objects. The
[study](results/resident-cache-v1-2026-09-27/README.md) gives the complete binary,
family, and exploratory reproduction commands. Larger cases can be expensive.

### Held-out comparison

Choose an unused corpus directory with exactly three subdirectories named
`source`, `structured` and `binary`. Supply distinct regular files of at
least 64 bytes in each. Use files reserved before tuning. The report contains
sampled bytes and path names, so choose material suitable for the intended audience.

```sh
export PYTHONPATH=ppc/research
digest=$(python3 -m anchor_compression.heldout freeze --corpus corpus --manifest plan.json)
python3 -m anchor_compression.heldout evaluate --corpus corpus --manifest plan.json \
  --manifest-sha256 "$digest" --jobs 2 --output observed.json
python3 -m anchor_compression.heldout verify --corpus corpus --manifest plan.json \
  --manifest-sha256 "$digest" --output observed.json
```

Keep the manifest and its digest before evaluating. One deterministic slice
per file at 32, 48 and 64 bytes is tested with a four-byte seed and windows
of 2, 4 and 8 bytes per side. Slices can overlap. Each fixed order optimizes
the seed location independently. For each fragment the report selects the
cheapest fixed order and the cheapest of four directional controls. It sums
complete frames after raw fallback and retains ties and losses. Positive
`bytes_saved` favors adaptive scheduling. `joint_wins` counts strict wins
against both groups. Verification checks the original files, manifest, source
hashes, frame replay and summary arithmetic with the generating code. Re-run
the solver in a separate output file to independently reproduce the search.

The [directional cost study](diagnostics/README.md) separates the costs of
seed placement, reference retention, frame metadata and adaptive order.
It also tests whether a short frontier can lend unused capacity to the other
side without restoring evicted bytes.

## Tests and dataset checks

```sh
PYTHONPATH=ppc/research python3 -m unittest discover -s ppc/research/tests -v
PYTHONPATH=ppc/research python3 ppc/research/tests/verify_r1_results.py \
  --results-root ppc/research/results --output /tmp/anchor-data-check.json
```

The standard-library checker requires all three R1 sweeps. It checks raw
hashes, coverage, profile consistency, histograms and selected witness costs.
For a partial archive, `--allow-subset` labels the result as a subset.
The optional NumPy checker recomputes every forward, sequential and split
cost from the frozen domain without importing the reference parser.

```sh
python3 -O ppc/research/tests/verify_r1_profiles.py
```

For cache data in a normal checkout or source archive:

```sh
PYTHONPATH=ppc/research python3 ppc/research/verify_cache_results.py \
  --data-only --complete ppc/research/results/resident-cache-v1-2026-09-27
```

This mode checks hashes, complete domain coverage, every selected frame's
replay/accounting, statistics, and the local replay implementation's recorded
hash. It explicitly leaves historical Git source objects unchecked. Omit
`--data-only` for the stricter provenance check when those objects are available.
Both modes reject corrupt data and incompatible replay code. New experiments
should run from committed source so their commit and source hashes agree.

The [dataset guide](results/README.md) explains schemas, metadata sensitivity,
and full-sweep reproduction. See [related papers](../docs/related-work.md) for
scientific context.
