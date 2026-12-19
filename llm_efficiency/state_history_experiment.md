# State/history diagnostic: live-model experiment contract

**Checkpoint status: prepared, not evaluated.** No scored model batch has
been launched. The only model call so far was a separate JSON arithmetic
smoke check, which is not research-result evidence.

This experiment moves beyond token counting to exact answers from one local
LLM. It tests a deliberately typed synthetic history, not general coding-agent
performance. Its dependency-retention mechanisms are established ideas; see
[the targeted primary-source review](state_history_prior_art.md). This is
preparatory evidence toward the research goal, not a novelty claim.

## Fixed design, before model evaluation

Use the 24 cases frozen in `state_history_workload.json`: six archetypes with
four variants, containing 32 events each. Each event is an observation, an
explicit requirement with references to earlier events, or an explicit
requirement resolution. The query is separate from history and is never
passed to a projection function. Generator truth comes from full history.
Case IDs, variant labels, expected answers and evidence IDs never enter the
model prompt. There is no learned dependency extractor.

The domain includes current facts, requirements bound to superseded boolean
values, transitive references through resolved requirements, active
requirement IDs, arbitrary historical observations, and resolved-requirement
values. The final two classes deliberately challenge information outside
the active-reference retention contract. Keep their failures in overall
scores and show the classes separately.

Exact paired histories share current observations, requirement messages,
resolutions and query but differ in a referenced old value. Verify their
projected-context collisions before inference. Such collisions establish
information loss for that representation independently of a model's answers;
this elementary observation is not a new theorem.

## Seven query-agnostic controls

The first six policies retain original event records in chronological order.
All policies use compact JSON and the same system/query instructions:

1. `full`: every event, already minified.
2. `recent8`: the last eight events.
3. `recent_matched`: the longest event suffix whose context-only `o200k_base`
   token count fits the `live_closure` count. This is a declared reference
   tokenizer budget, **not** equality in the local model's tokenizer. Report
   the local model's actual prompt counts independently.
4. `latest_all_instructions`: latest observation per key, all requirement
   records, and all resolution records. This is a stronger simple baseline
   than deleting older user instructions.
5. `live_closure`: latest observations, unresolved requirement roots and
   every observation/requirement reachable through their explicit refs.
   Preserve all resolution records, including closure status for any
   resolved requirement reached from an active one.
6. `archive_closure`: latest observations and reference closure rooted at
   **every** requirement, resolved or unresolved, plus all resolutions.
7. `typed_store`: materialize latest observation records and, for each active
   requirement, attach its transitively bound original observation records
   directly. This established typed-store control removes dependency traversal
   from the model's task; it has no access to the final query. Its schema
   records active root IDs and original bound IDs/versions/values. Requirement
   prose and resolved intermediate nodes are compiled away, so it preserves
   the specified supported query semantics, not the full original transcript.
   This arm was added before any scored inference following the prior-art audit.

Projections are partial histories: an orphan resolution may refer to an
omitted requirement. Original full-history validation is therefore not a
valid test for a partial projection. The first six arms rewrite no event
text or value; the seventh is an explicitly separate compiled-view control.
Neither a summary model nor the final query chooses retained records.

## Model, protocol and complete accounting

Use only the installed local `qwen3.5:0.8b`, digest
`f3817196d142eaf72ce79dfebe53dcb20bd21da87ce13e138a8f8e10a866b3a4`,
Q8_0, through Ollama at `127.0.0.1:11434`. No cloud model, paid API or model
download. The runner checks the digest before starting and records the server
version and source/workload hashes. An unrelated integer-addition smoke check
established API/JSON availability; it is not part of benchmark accuracy.

Freeze temperature 0, seed 20260927, top_k=1, top_p=1,
presence_penalty=0, context 8192, output limit 96, thinking disabled, and a
JSON schema requiring exactly one `answer` field. Use the exact system prompt
and request schema in `run_state_history.py`. One call per case/policy gives
168 calls. Shuffle cases with seed 20260927 and rotate policy order cyclically
by case index. Do not tune prompts after inspecting scored responses.

The model must answer `UNKNOWN` when the supplied records are insufficient.
Score exact parsed JSON answers, with strict type matching (in particular,
false is not numeric zero). Invalid JSON, missing/extra fields, wrong values,
incorrect types and abstention on a determinate question are not successes.
Raw responses remain in the artifact. Show accuracy on every class, including
the deliberately unsupported questions, and paired gains/losses versus full
history. Do not report accuracy only where the candidate succeeds.

Count every call's Ollama-reported input and generated-output tokens, including
wrong answers and abstentions. Record projection CPU time, request wall time,
and server timing/cached-token fields when supplied. Missing cache counts mean
unavailable, not zero. There are no retries, retrieval calls or LLM-compactor
calls in this first pass; consequently no recovery cost is silently omitted.
Any later recovery-enabled comparison must retain and charge these first calls
as well as all additional requests and response tokens.

Requests share one local server with recorded, uncontrolled cache state and
hardware scheduling. Timing is observational and cannot support a speedup
claim. Token counts do not establish FLOPs or energy savings. The model is
small and quantized; results cannot establish performance for other models.

## Acceptance and remaining obligations

Before evaluation: freeze data, reject invalid full histories, check exact
truth, independently test projections and paired collisions, and commit the
source contract. After evaluation: independently verify all 168 stored
requests, prompt hashes, policy selections, raw response grading, token
totals, task coverage and summary arithmetic without making more model calls.
Preserve interruptions/errors explicitly rather than silently rerunning them.

The hypothesis survives only if active-reference retention offers a useful
measured accuracy/token tradeoff against the strongest relevant controls.
Even a positive result leaves held-out workloads, larger models, free-text
dependency discovery, recovery-enabled comparisons, real resource use and
originality unresolved. The overall research goal remains open.
