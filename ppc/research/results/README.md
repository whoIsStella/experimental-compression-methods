# R1 exact evidence

The primary sweep is `r1-binary-k2-m2`: every binary string of each completed
length, with all legal length-2 anchors, minimum match 2, no maximum match.
`r1-binary-k1-m2` and `r1-binary-k3-m2` are smaller sensitivity controls.

Each length has:

- `nNN.json`: configuration, generating commit, source hashes, elapsed time,
  counts, complete scalar histograms, and lexicographically first witnesses
  for every observed value (including ties and negative values).
- `nNN.jsonl.gz`: one raw record per string, in lexicographic order, with all
  anchor costs, selected-anchor metrics, and fixed-field bit sensitivity.

Take the first positive-value witness across lengths in ascending order to
obtain the shortest, then lexicographically smallest witness for that gain.
A JSON summary is written only after its entire raw stream completes. A raw
file without its summary is incomplete and must not be used as evidence.
Existing outputs are never overwritten. Gzip timestamps are zeroed. Timings
and provenance are expected to differ across machines; compare decoded raw
rows and histograms when reproducing. Runs use one Python process, no symmetry
reduction or heuristic pruning. Timings include validation, metrics and I/O,
and may include contention with family probes/tests; they are feasibility
measurements, not controlled performance benchmarks.

Reproduce from the repository root (use fresh output directories):

```sh
PYTHONPATH=ppc/research python -m middle_out.characterize --max-length 16 --output-dir /tmp/r1-k2
PYTHONPATH=ppc/research python -m middle_out.characterize --max-length 10 --anchor-length 1 --output-dir /tmp/r1-k1
PYTHONPATH=ppc/research python -m middle_out.characterize --max-length 10 --anchor-length 3 --output-dir /tmp/r1-k3
PYTHONPATH=ppc/research python -m middle_out.r1_followup --sweep-dir /tmp/r1-k2 --output /tmp/r1-followup.json.gz
PYTHONPATH=ppc/research python -m unittest discover -s ppc/research/tests -v
```

`r1-followup.json.gz` contains independent reversal/complement cost-profile
checks, comparison against the better of the two forward directions,
anchor-occurrence controls, exact family probes, and full traces for all
histogram witnesses and extrema. Family probes reach beyond the exhaustive
length; their domains are listed in each row and are **not** exhaustive.
Reverse-forward trace coordinates refer to the reversed string. In this
followup, `configuration.max_length` denotes the parent exhaustive sweep
bound; family strings reach length 72 and are fully included in their rows.

The generating commit is the code state at run start, not the later commit
that archives output. Source SHA-256 values make that code auditable even
when `dirty` is true because earlier generated artifacts are present. The
primary run began at a clean commit; code was not changed in its running
process. Later analysis modules were added in a separate commit.

Secondary metrics are explicitly representative-dependent. `seq_depth` and
`split_depth` refer to the selected best-cost anchor's BFS parse;
`*_fixed_representative_max_depth` takes the maximum over one BFS parse per
anchor, including cost-suboptimal anchors. Neither searches all tied paths
or sources. `seq_switches` counts changes in the selected sequential phrase
order; split streams have no prescribed interleaving and no switch statistic.
`split_parallelism` is work/span with the raw anchor charged first, with exact
rational histogram keys. These are not measured speedups.

The metadata scenario is only a sensitivity calculation on those selected
structural parses: externally known input and anchor lengths; eight-bit raw
bytes; one kind bit per phrase; `w=max(1,ceil(log2(n)))` bits each for source
and length-minus-one; `w` anchor-position bits; sequential side bits; `w` bits
for split's left-phrase count. It omits alignment, framing, entropy coding,
checksums and decoder implementation costs. It neither defines a production
format nor solves the minimum-bit parse problem. `*_saving_erased_by_metadata`
means a strict structural saving becomes a bit tie or loss under this one
scenario. Comparisons are bits-to-bits, never phrases-to-bytes.

Audit the archived evidence without rerunning the full sweep:

```sh
PYTHONPATH=ppc/research python ppc/research/tests/verify_r1_results.py --results-root ppc/research/results --output /tmp/r1-verification.json
```

The verifier requires every configured length to be complete, checks raw
hashes, binary enumeration coverage, histograms, lexicographic witnesses,
counts and maxima, and independently reparses all anchors of each length's
extremal and gain/gap witnesses with explicit source enumeration. It does not
independently reparse every raw row. `r1-verification.json` records the actual
coverage and verifier source hashes.

The full followup JSON is gzip-compressed to keep generated phrase traces out
of the code-review diff. Decompression preserves the original JSON bytes; the
followup command accepts either `.json` or `.json.gz` output paths.

`r1-publication.json` maps the original experiment commit SHAs to published
equivalents with **identical Git trees**. Only unpublished author/committer
metadata was recreated to use empty email fields. The experiment artifacts
retain the actual run SHAs; use the mapping to inspect their equivalent
source on GitHub. Existing remote history was not rewritten.
