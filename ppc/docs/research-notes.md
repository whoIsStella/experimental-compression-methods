# Research notes

## What was kept

The project started with several useful ideas:

- separate C++ and Rust implementations;
- a stable C ABI;
- LZ-style parsing;
- an entropy-coding stage;
- benchmarking against established compressors;
- hardware/performance metrics;
- an anchor-based parsing hypothesis.

Those are still useful research directions.

## What was removed from the active baseline

The first prototype's LZ implementation emitted literals in an anchor-based traversal order, but the decoder emitted them sequentially. It therefore did not implement a lossless round trip.

The rANS layer serialized tokens directly and was not an entropy coder.

Both were removed from the active build rather than benchmarked as if they were complete.

## Baseline policy

PPC1 is intentionally conservative.

A proposed change should first preserve:

1. lossless round trip;
2. deterministic format;
3. bounds-safe decoding;
4. C++/Rust parity where the feature exists in both implementations.

Then it can be evaluated for compression and performance.

## Anchor-based compression

The anchor-based idea is not discarded.

A valid experiment needs to answer:

- What reversible representation records the parse/order?
- Does the additional ordering metadata erase any ratio gain?
- Does it expose independent regions that can be encoded in parallel?
- What is the effect on match distance distribution?
- Does it improve latency, ratio, or cache behavior on any identifiable corpus?

Until those are measured, it remains a hypothesis rather than a codec feature.

## Entropy coding

A future rANS stage should operate on a defined symbol stream with:

- normalized frequency tables;
- deterministic table serialization;
- exact decoder bounds;
- malformed-input handling;
- independent round-trip tests;
- measured gain relative to the token-stream overhead it adds.

## Parallelization

Block-level parallelism is the safest first target.

Research questions:

- block size versus ratio loss;
- independent dictionaries versus shared dictionaries;
- deterministic output ordering;
- thread scheduling overhead;
- decode scalability;
- memory amplification;
- first-byte latency.

## Measurement

A candidate never receives a ratio/speed score unless its output decodes byte-for-byte to the original input.

Primary metrics should stay separate:

- ratio;
- encode throughput;
- decode throughput;
- encode latency;
- decode latency;
- peak memory;
- optional hardware counters and measured energy.

Composite scores may help visualization but should not replace the raw measurements.
