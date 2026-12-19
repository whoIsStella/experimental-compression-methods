# Token and prefix-cache accounting baseline

On this frozen synthetic workload, switching to minified JSON halfway through
the history reduces logical input tokens but increases newly prefilled input
tokens in the declared cache simulation. Consistent minification from the
first request reduces both measures. This is a non-novel accounting baseline,
not evidence of a new compression method or better model performance.

The work supports the [research contract](RESEARCH_CONTRACT.md).

## Frozen workload and measurement

[`workload.json`](workload.json) was written before the first measurement. It
contains 24 deterministic synthetic component observations, requests containing
the first 1 through 24 observations, fixed prompt text, both tokenizer names,
all three cache block sizes, and the switch at request 13. Its SHA256 is
`84443911fd47a9acdecb05341a6ac603b097e702848e5a58157f2d5048ce135c`.

The policies are pretty JSON throughout, minified JSON throughout, and pretty
JSON for requests 1–12 followed by minified JSON for requests 13–24. Every
snapshot is independently parsed back to the same JSON value. Minification
removes formatting whitespace; no observations, keys, or values are removed.

Tokenization uses installed `tiktoken==0.12.0`, `cl100k_base`, and `o200k_base`.
These are plain-text input counts, without a chat envelope or generated output.
The artifact records script/workload hashes, tokenizer vocabulary and regex
fingerprints, per-request prompt and semantic hashes, and every measured row.

Each policy/tokenizer/block-size run starts with an empty independent cache.
The simulated cache retains complete prefix blocks from **all prior requests**
without eviction or expiration. A block can be reused only when the entire
preceding token prefix also matches; partial trailing blocks never count as
hits. Block sizes are 16, 64, and 128 tokens.

For every request:

```
logical input tokens = cache-hit tokens + newly-prefilled tokens
```

## Results

Totals for the predeclared 64-token block size:

| Tokenizer | Policy | Logical tokens | Cache-hit tokens | Newly-prefilled tokens |
| --- | --- | ---: | ---: | ---: |
| cl100k_base | Pretty throughout | 40,704 | 36,544 | 4,160 |
| cl100k_base | Minified throughout | 25,404 | 22,528 | 2,876 |
| cl100k_base | Switch at request 13 | 29,382 | 24,896 | 4,486 |
| o200k_base | Pretty throughout | 41,004 | 36,800 | 4,204 |
| o200k_base | Minified throughout | 26,004 | 23,040 | 2,964 |
| o200k_base | Switch at request 13 | 29,904 | 25,344 | 4,560 |

The switch policy changes total newly-prefilled tokens versus pretty JSON by:

| Tokenizer | Block 16 | Block 64 | Block 128 | Logical tokens saved |
| --- | ---: | ---: | ---: | ---: |
| cl100k_base | +374 | +326 | +70 | 11,322 |
| o200k_base | +420 | +356 | +292 | 11,100 |

Thus the logical-token/prefill tradeoff occurs in all six declared combinations.
At request 13 with 64-token blocks, cl100k's pretty request needs 163 newly
prefilled tokens; switching to the shorter representation needs 1,100 because
none of its full prefix blocks match the previous pretty histories. Subsequent
minified requests regain reuse. The consistent-minification control saves
1,224–1,348 newly-prefilled tokens across the six combinations.

All results, including both beneficial and adverse comparisons, are retained
in [`results.json`](results.json). The workload was not changed after viewing
these measurements.

## Reproduction and checks

From the repository root, with the pinned dependency already available:

```sh
python -m unittest discover -s llm_efficiency -p test_baseline.py -v
python llm_efficiency/baseline.py
python llm_efficiency/verify_cache_accounting.py
```

Six small tests cover partial blocks, a matching later block with a mismatched
prefix, reuse from an earlier non-immediate request, independent all-prior
longest-common-prefix accounting, and JSON preservation. The experiment checks
72 policy snapshots and writes 432 per-request cache-accounting rows.

The independent verifier searches every prior token sequence directly for the
longest common prefix instead of using the construction's trie. It verified
all 432 rows across 18 runs, 72 semantic snapshots, all 12 comparisons, and
the recorded source, workload, vocabulary, and regex fingerprints. The saved
report is [`verification.json`](verification.json).

## Evidence boundaries

The [next live-model experiment](state_history_experiment.md) is prepared
but **has not run**. It freezes 24 state/history cases and seven controls,
including an archive and an established typed-store baseline. Its independent
truth/projection checks are prerequisites, not measured LLM accuracy. The
[prior-art review](state_history_prior_art.md) records substantial collisions
and keeps originality unresolved.

This is an idealized unbounded full-block prefix-cache simulation, not a
forecast of hosted-provider cache hits. Actual message eligibility, cache
capacity, eviction, TTL, routing, and implementation details can differ.
Newly-prefilled token counts are not total FLOPs: new tokens can attend to the
retained prefix, and shorter contexts may reduce that work even when this
count increases. No model API was called. Latency, energy, cost, task quality,
and real server cache behavior were not measured. No inference about those
outcomes or novelty follows from these token counts.
