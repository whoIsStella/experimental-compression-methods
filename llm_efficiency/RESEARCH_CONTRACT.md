# LLM efficiency and token conservation

## Target and claim boundary

Find a reproducible improvement in the resources needed to complete an LLM
task while preserving a declared acceptance criterion. Originality is a
research objective, not an assumption. No claim that humans have never seen
a result is justified by a failed literature search or a passing benchmark.

This track is separate from the byte-codec experiments in `ppc/`. Fewer
compressed bytes do not imply fewer tokenizer tokens; fewer logical input
tokens do not imply less recomputation; unchanged parseable data does not
imply unchanged model behavior.

## Conservation rules and measurements

Preserve task instructions, unresolved constraints, provenance/version
identity, and any data required by the chosen correctness oracle. A lossy
transformation must declare what can be lost and how failures are detected.
Recovery stores and retrieval tools are part of the system being measured.

Report these quantities separately, without a composite score:

- Logical input tokens, generated output tokens, compressor tokens, and
  tokens spent on retries and recovery over the **whole task**.
- Exact-prefix cached versus newly prefilled token positions.
  Model cache capacity, block size, eviction, tokenizer and model state.
  These counts are not FLOPs: each new position still attends to its prefix,
  so context length also affects work. Actual servers may restrict eligible
  cache breakpoints beyond identical full token blocks.
- End-to-end latency, compressor time, memory and energy **when measured**.
  A token-count simulator cannot establish these physical quantities.
- Exact task success where an executable oracle exists; otherwise a fixed
  quality metric with failure examples and uncertainty.
- API billing separately from compute. Provider accounting is not universal.

Controls should include the original input, inexpensive syntax minification
where semantics permit it, simple observation masking, and an appropriate
established compression method. Optimize controls fairly; include adversarial
negations, exceptions, changed requirements, stale versions and cache misses.

## Closest primary-source collisions

| Source | Established ingredient | Boundary for this research |
| --- | --- | --- |
| [Selective Context, EMNLP 2023](https://aclanthology.org/2023.emnlp-main.391/) | Context reduction through information-based pruning. | Measured quality tradeoffs are not semantic losslessness. |
| [LLMLingua-2, ACL Findings 2024](https://aclanthology.org/2024.findings-acl.57/) | Learned extractive, task-agnostic prompt compression. | Retaining only original words does not prevent a deletion from changing meaning. Use downstream acceptance checks. |
| [Fundamental Limits of Prompt Compression, NeurIPS 2024](https://papers.nips.cc/paper_files/paper/2024/hash/ac8fbba029dadca99d6b8c3f913d3ed6-Abstract-Conference.html) | A fixed-decoder rate–distortion formulation and query-aware variable-rate optimization. | A generic token/quality frontier is already studied. Bounds depend on distributions, representations, decoder and distortion. |
| [PagedAttention, SOSP 2023](https://arxiv.org/abs/2309.06180), [vLLM prefix caching](https://github.com/vllm-project/vllm/blob/main/docs/design/prefix_caching.md) | Efficient KV storage and reuse of identical prefix computation. | Exact reuse does not shorten logical context; distinguish it from approximate KV pruning. |
| [The Complexity Trap, 2025 revision 3](https://arxiv.org/abs/2508.21433v3) | Direct comparison of observation masking, LLM summaries and a hybrid for coding agents. | Masking or a masking/summary hybrid alone is not an original contribution. Aggregate solve rates do not guarantee each task is preserved. |
| [Getting the Most Out of Your Tokenizer, ICML 2024](https://proceedings.mlr.press/v235/dagan24a.html) | Tokenizer specialization affects context use and model efficiency. | Replacing a pretrained tokenizer requires compatibility/adaptation; token count alone is insufficient. |

This is a bounded starting review, not a completed novelty search.

## First executable control

Measure exact tokenizer counts for semantically equivalent JSON observation
histories. Compare consistently formatted history with a mid-trajectory
change to minified formatting. Simulate an explicit exact-prefix cache and
record total logical and newly-prefilled tokens separately. Assert JSON
equality at every step and independently test the cache accounting.

This is a diagnostic baseline for a known cache-invalidation mechanism,
not a new method, a live serving benchmark, or evidence about model quality.
It prevents a later experiment from treating fewer prompt tokens as proof
of lower compute. No remote model calls or paid inference are needed.

The specific collision search also located
[Don't Break the Cache](https://arxiv.org/abs/2601.06007),
[Cache-Aware Prompt Compression](https://arxiv.org/abs/2607.15516), and an
[Anthropic engineering postmortem](https://www.anthropic.com/engineering/april-23-postmortem)
describing cache misses caused by removing earlier reasoning history. Thus
even the narrower compaction/cache tradeoff must be treated as established
prior art, not as a candidate originality claim.

## Candidate next falsification experiments

1. **Versioned tool observations.** Compare recency masking with retaining
   current file/version observations and explicit supersession records.
   Charge recovery reads. Test whether stale-state mistakes and repeated
   reads decrease without losing historical constraints.
2. **Changed requirements.** Freeze a distribution of future questions
   before compaction, including negations, exceptions and numerical bounds.
   Reveal the question only after compression and test recovery costs and
   exact answers against full history.
3. **Compaction/cache crossover.** Run a real serving implementation under
   measured cache capacity and eviction. Compare fewer tokens with preserved
   prefix reuse and charge the compactor, retries and subsequent turns.

These are hypotheses. Choose a bounded
workload and acceptance test before tuning a policy. Preserve failures and
separate development fixtures from held-out evaluation. A candidate must
survive the strongest relevant simple control before broader experiments.

## Remaining obligations

Select a bounded task workload; verify actual model-task quality; measure a real cache
and physical resource use if making compute/energy claims; broaden the
prior-art search around any concrete positive result. The existing local
tokenizer baseline cannot discharge those obligations.
