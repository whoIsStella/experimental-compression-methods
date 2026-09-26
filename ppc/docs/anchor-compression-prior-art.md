# Anchor-based compression prior-art map

This is a working prior-art boundary, not a novelty claim. It should be expanded before any publication or patent language.

## 1. Macro schemes and bidirectional references

Storer and Szymanski's 1982 macro-scheme framework is foundational prior art for replacing repeated substrings with references to other copies.

**Reference**

James A. Storer and Thomas G. Szymanski, "Data Compression via Textual Substitution," *Journal of the ACM* 29(4), 1982.

DOI: https://doi.org/10.1145/322344.322346

Why it matters for anchor-based compression:

- arbitrary macro references and reconstruction constraints are old ideas;
- allowing a phrase to refer to bytes that appear to its right is not novel by itself;
- general bidirectional macro schemes focus on validity/acyclicity of the reference relation, not on anchor-based compression's monotone single-interval decode schedule.

Anchor-based compression should therefore be framed as a **restricted scheduling/reference model**, not as the invention of bidirectional dictionary compression.

## 2. LZRR

LZRR is a practical LZ77 variant that allows right references and guarantees a phrase count no larger than ordinary LZ77.

**Reference**

"LZRR: LZ77 parsing with right reference," *Information and Computation* 285(B), 2022, 104859.

DOI: https://doi.org/10.1016/j.ic.2021.104859

Why it matters:

- "can reference to the right" is already established;
- phrase-count dominance over LZ77 is already known in a less restricted bidirectional setting;
- anchor-based compression must be compared against LZRR or another auditable bidirectional implementation before making strong compression claims.

Candidate distinction:

- anchor-based compression requires one decoded interval that grows monotonically from an anchor;
- Anchor-Split additionally constrains the two sides to independent post-anchor dependency graphs.

Whether those restrictions create useful runtime properties is an empirical question.

## 3. String attractors

String attractors provide a unifying combinatorial view of dictionary compression: a small set of positions can intersect occurrences of every distinct substring.

**References**

Nicola Prezza, "String Attractors," 2017:
https://arxiv.org/abs/1709.05314

Dominik Kempa and Nicola Prezza, "At the Roots of Dictionary Compression: String Attractors," STOC 2018.

DOI: https://doi.org/10.1145/3188745.3188814

Why it matters:

- the idea that a small set of strategically useful positions can explain repetitive structure is established;
- attractor positions are a natural source of anchor heuristics;
- an attractor is not itself a anchor-based decoding schedule or wire format.

Research opportunity:

Test whether attractor-inspired candidate positions reduce anchor-search regret without paying for exhaustive parsing.

## 4. LZ-End and random access

LZ-End was introduced to retain compression close to LZ77 while improving text extraction/random access.

**Reference**

Sebastian Kreft and Gonzalo Navarro, "On Compressing and Indexing Repetitive Sequences," *Theoretical Computer Science* 483, 2013, 115-133. Earlier versions appeared at DCC 2010 and CPM 2011.

DOI: https://doi.org/10.1016/j.tcs.2012.02.006

Why it matters:

- "compression plus access behavior" is an established research axis;
- anchor-based compression time-to-region claims must be compared against existing random-access / extraction-oriented compressed representations;
- decoding an anchor first is not automatically useful unless it improves a real region-access workload.

## 5. What anchor-based compression is actually testing

The candidate research distinction is the combination of these constraints:

1. a non-empty anchor interval is decoded first;
2. decoded coverage is always one contiguous interval;
3. each phrase extends exactly one frontier;
4. every match source is entirely decoded before the phrase executes;
5. Anchor-Split optionally forbids cross-frontier post-anchor dependencies.

This gives acyclicity by construction and creates explicit frontier/dependency structure.

The scientific questions are therefore not:

- "Can references point right?"
- "Can an anchor represent repetitive structure?"
- "Can compressed data support random access?"
- "Can LZ decoding be parallelized?"

All of those have prior art.

The questions are:

- What phrase/byte cost does the monotone interval restriction impose or save?
- Does anchor choice expose useful repetition that forward parsing misses?
- Does Anchor-Split buy measurable parallel decode without unacceptable ratio loss?
- Does anchor-first ordering improve time-to-region for real consumers?
- Can optimal or approximate anchor/parse selection be characterized theoretically?

## 6. Prior-art work still required

Before novelty language:

- survey modern bidirectional macro-scheme approximation work;
- inspect LZRR implementation and exact parsing rules;
- survey parallel LZ77/LZ4/zstd decode designs;
- survey random-access and partial-decompression formats;
- search patents around bidirectional/frontier/anchor-based dictionary coding;
- search non-academic codecs and storage systems;
- compare terminology against "anchor-based," "inside-out," "bidirectional," "two-ended," "anchor-based," "seeded," and "radial" compression.

No claim in this repository should say anchor-based compression is novel until that work is complete.
