# Compression research tools

This directory contains deliberately slow reference implementations used to answer structural questions before optimized codec work begins.

## Anchor-based compression

Run tests from `ppc/`:

```bash
PYTHONPATH=research python3 -m unittest discover -s research/tests -v
```

Analyze a file slice:

```bash
PYTHONPATH=research python3 -m anchor_compression.cli FILE \
  --length 48 \
  --anchor-length 4
```

Run an exhaustive binary-string sweep:

```bash
PYTHONPATH=research python3 -m anchor_compression.exhaustive \
  --max-length 8 \
  --anchor-length 2 \
  --min-match 2
```

The reference search reports structural phrase costs and dependency metrics.
Those results do not establish compressed-byte or throughput improvements.

## Compression research

The research target is an improved lossless compression method, measured by
complete encoded size, encode/decode time, and memory. See the
[research agenda](../docs/compression-research-agenda.md) for the candidate
mechanism, competing work, and experiments that can reject it.

`anchor_compression.codec` is a separate experimental byte-codec baseline.
It supplies midpoint and forward controls using the same format and matcher,
with bounded blocks, raw fallback, CRC32, and strict decode limits. It does
not implement the proposed resident-source-cache optimization and is not a
production codec or a novelty claim.

```python
from anchor_compression.codec import compress, decompress

encoded = compress(data, strategy="anchor")
assert decompress(encoded) == data
forward_control = compress(data, strategy="forward")
```

The API holds complete input/output buffers. Only matcher state is bounded
per block; this is not a streaming-memory guarantee.

## Name and evidence migration

The separate `anchor_compression.cache_search` oracle implements exact
resident-source parsing under the [ACR1 contract](../docs/resident-cache-experiment.md).
See the [finite results](results/resident-cache-v1-2026-09-27/README.md) for
reproduction commands, independent checks, losses, and scheduling witnesses.
It is deliberately slow, uses static byte prices, and makes no runtime or
LLM-token-efficiency claim.

Active commands now use `anchor_compression`; the two exact models are
Anchor-Sequential and Anchor-Split. CLI JSON keys use `anchor_` instead of
`mo_`. Historical R1 artifacts, their source hashes, and their recorded
`ppc-mo-unit-phrase-v1` model identifier are intentionally unchanged. Their
original commands run at the recorded commits; for the renamed working
tree, replace `middle_out` with `anchor_compression` in those commands.
The format of R1 rows and their numerical meaning are unchanged. The old
package path is removed rather than retained as a second implementation.
