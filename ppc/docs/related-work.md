# Related papers and compression systems

These papers provide context for interpreting anchor placement, bidirectional
references, encoded-byte optimization, and reference residency. The comparisons
below identify relevant differences in definitions; they do not establish that
the models or results in this repository are new.

## Dictionary compression and bidirectional references

- James A. Storer and Thomas G. Szymanski, **Data Compression via Textual
  Substitution**, *Journal of the ACM* 29(4), 928–951, 1982.
  [Publisher record](https://doi.org/10.1145/322344.322346).
  A foundational reference for textual substitution and macro schemes. Replacing
  repeated substrings with references is established compression methodology.
- Takaaki Nishimoto and Yasuo Tabei, **LZRR: LZ77 Parsing with Right Reference**,
  *Information and Computation* 285(B), 104859, 2022.
  [Paper](https://www.sciencedirect.com/science/article/pii/S0890540121001917),
  [preprint](https://arxiv.org/abs/1812.04261).
  LZRR allows right references and guarantees no more phrases than LZ77 under
  its definitions. Right references alone are therefore not a new contribution.
  The anchor model imposes a different restriction: a single contiguous decoded
  interval grows outward, and every match source is already decoded.
- Nicola Prezza, **String Attractors**, 2017.
  [Paper](https://arxiv.org/abs/1709.05314).
  An attractor is a set of positions intersecting an occurrence of every distinct
  substring. It connects several repetitiveness measures and compression
  families. Such positions are not themselves a frontier schedule or byte format.
- Sebastian Kreft and Gonzalo Navarro, **On Compressing and Indexing Repetitive
  Sequences**, *Theoretical Computer Science* 483, 115–133, 2013.
  [Authors' summary](https://users.dcc.uchile.cl/~gnavarro/abstracts/tcs12.html),
  [DOI](https://doi.org/10.1016/j.tcs.2012.02.006).
  LZ-End combines compression with efficient substring extraction. Random access
  and extraction cost are established research objectives; an anchor-first
  representation does not imply an advantage for either.

## Byte cost, access cost, and resident dictionaries

- Paolo Ferragina, Igor Nitto, and Rossano Venturini, **Bit-Optimal Lempel-Ziv
  Compression**, 2008 preprint.
  [Paper](https://arxiv.org/abs/0802.0835).
  This work optimizes encoded size for a general class of variable-length
  codewords. Minimizing phrase count and minimizing bytes are different
  objectives; using shortest-path optimization does not establish novelty.
- Andrea Farruggia, Paolo Ferragina, Antonio Frangioni, and Rossano Venturini,
  **Bicriteria Data Compression**, 2013 preprint.
  [Paper](https://arxiv.org/abs/1307.3872).
  The study formalizes tradeoffs between compressed size and decompression time
  using weighted parsing graphs. ACR1 instead makes some sources illegal once
  they cease to be resident. Modeled access time and a residency constraint are
  distinct quantities.
- Patrick Dinklage, Jonas Ellert, Johannes Fischer, Dominik Köppl, and Manuel
  Penschuck, **Bidirectional Text Compression in External Memory**, ESA 2019.
  [Paper](https://drops.dagstuhl.de/entities/document/10.4230/LIPIcs.ESA.2019.41).
  This provides external-memory methods for bidirectional compression and
  decompression. Limited RAM alone is not a distinguishing contribution. ACR1
  additionally forbids reloading evicted output as a reference source.
- Zsuzsanna Lipták, Francesco Masillo, and Gonzalo Navarro, **BAT-LZ Out of
  Hell**, 2024.
  [Paper](https://arxiv.org/abs/2403.09893).
  Bounded-access LZ constrains access costs in the reference structure. A limit
  on reference-chain traversal is different from ACR1's bound on resident
  source positions.
- Jyrki Alakuijala and Zoltán Szabadka, **Brotli Compressed Data Format**,
  RFC 7932, 2016.
  [Static dictionary specification](https://datatracker.ietf.org/doc/html/rfc7932#section-8).
  Brotli combines a static dictionary with backward references. A persistent
  dictionary is established practice; ACR1 charges an input-specific anchor and
  maintains two outward windows.

## Reading the results

The [phrase-count study](anchor-phrase-study.md) concerns a no-overlap structural
model. The [ABC1 benchmark](../research/results/anchor-baseline-2026-09-26/README.md)
compares actual implementations and retains adverse performance results. The
[ACR1 study](../research/results/resident-cache-v1-2026-09-27/README.md) includes
complete frame costs and equal-budget directional controls. None of these
quantities can substitute for the others.
