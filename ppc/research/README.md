# Compression research tools

The `anchor_compression` package supplies exact phrase and byte-cost models,
an experimental byte codec, corpus benchmarks, and dataset checkers. Requires
Python 3.11+. The reference algorithms use the standard library; the optional
`zstandard` package enables zstd comparisons in the Python benchmark.

Run commands below from the repository root. Use fresh output directories for
experiments; characterization and cache sweeps refuse to overwrite completed
results. The benchmark overwrites its requested output, so give it a new path.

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

## Tests and dataset checks

```sh
PYTHONPATH=ppc/research python3 -m unittest discover -s ppc/research/tests -v
PYTHONPATH=ppc/research python3 ppc/research/tests/verify_r1_results.py \
  --results-root ppc/research/results --output /tmp/anchor-data-check.json
```

The dataset checker compares raw hashes, coverage, histograms, and selected
witness costs using an independent recurrence. It does not re-solve every row.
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
