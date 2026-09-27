# State/history compaction: bounded prior-art audit

Audit date: 2026-09-26. This memo applies the evidence boundary in
`RESEARCH_CONTRACT.md` to the planned synthetic state/history experiment.
The established ingredients are substantial: temporal memory, history
projections, selective forgetting, context folding, and tracing from live
roots. No new algorithm or first-ever result is established here.

## Closest primary sources

| Source and date | Direct collision | Boundary relevant to this experiment |
| --- | --- | --- |
| [AgentFold, Ye et al., 2025-10-28, v1](https://arxiv.org/html/2510.24699v1) | Sections 3.1–3.3 maintain an invariant user question, multiscale summaries, and the latest interaction; learned directives condense individual interactions or consolidate completed subtasks. Selective tool-history compaction is already a central mechanism. | Its reported web-agent performance is empirical, not a guarantee that every unresolved instruction or historical version survives. A frozen initial question differs from subsequently revealed questions and changing obligations. Do not claim that preserving the user task during folding is new. |
| [LongMemEval, Wu et al., submitted 2024-10-14; inspected v2](https://arxiv.org/html/2410.10813v2) | Sections 3–4 sequentially ingest sessions, then answer a later question using indexing, retrieval, and reading. Knowledge updates, temporal reasoning, multi-session synthesis, preferences, and abstention are explicit tasks. | Revealing a question after memory construction is already established. The benchmark tests answer quality; it does not establish universal losslessness. Its discussion also recognizes index-maintenance costs. A changed-query protocol by itself is not a distinction. |
| [MemoryAgentBench, Hu et al., submitted 2025-07-07; v4 dated 2026-06-28](https://arxiv.org/html/2507.05257v4) | FactConsolidation tests single/multihop reasoning with later facts overriding older ones. Sequential memory construction precedes query execution. Appendices E, I, J, and K include construction/query latency, amortized costs, token-budget comparisons, and overwrite-policy ablations. | Supersession tests and cost-aware memory evaluation already exist. Appendix I excludes one-time embedding indexing costs; Appendix J uses processed tokens as its compute proxy. Neither is an energy measurement. Our obligation-specific references differ from the stated latest-fact rule, but that difference alone establishes no novelty. |
| [Zep/Graphiti, Rasmussen et al., 2025-01-20, v1](https://arxiv.org/html/2501.13956v1) | Sections 2–3 retain raw episodes, source links, temporal fact validity, current and historical relationships, and contradiction-driven invalidation. Version-aware memory and provenance-backed recovery are direct collisions. | Raw episode preservation is distinct from accurate extraction, retrieval, or answering. Semantic extraction and contradiction detection use LLMs. Section 2.1 says bidirectional episode/semantic traversal was not directly evaluated; Table 2 reports response latency/context size, not a complete ingestion ledger. |
| [Event Sourcing, Martin Fowler, 2005-12-12](https://martinfowler.com/eaaDev/EventSourcing.html) | An event log supports current-state projections, historical queries, snapshots, replay, and correction. The external-query discussion explicitly requires the original observed value when replaying, rather than a later value. | Current state cannot answer every historical question; retaining versions and references is standard systems design. Event sourcing preserves logged events, not automatically the adequacy of an LLM prompt or completeness of extracted obligations. |
| [Conservative GC Algorithmic Overview, Hans-J. Boehm, undated primary implementation documentation](https://www.hboehm.info/gc/gcdescr.html) | The mark phase starts from roots and recursively retains reachable objects; unreachable objects can be reclaimed. | Mapping unresolved obligations to roots and typed historical references to edges reuses standard reachability machinery. The domain-specific root semantics and empirical LLM behavior require testing; the transitive closure algorithm is not new. |

These sources are evidence of overlap, not interchangeable implementations.
In particular, arbitrary natural-language obligation extraction is harder than
following supplied typed references. The planned experiment supplies those
references and therefore cannot claim to solve their extraction.

## One sharply testable question

**On a frozen synthetic workload, does retaining the transitive historical
dependencies of active obligations improve exact answer accuracy per whole-task
token budget over both latest-state and all-obligation archive controls?**

Use paired histories with identical latest observations, requirement/resolution
messages, and final question, but different older referenced Boolean values
and therefore different oracle answers. Freeze questions before policy tuning
and reveal them only after compaction. Preserve task instructions in every
control. Include full minified history, recency observation masking, latest
observations plus every requirement/resolution message, reference closure from
all requirements (including resolved ones), and closure from active requirements.

The paired histories diagnose information sufficiency. If a projection maps
both histories to exactly the same retained prompt and has no recovery access,
a downstream model cannot reliably distinguish their different answers. This
is elementary information loss, not a novel theorem. With an archive, the
recovery path becomes part of the representation and must be measured.

The uncertain outcome is the **empirical crossover**: when the proportion of
resolved obligations grows, does active-root retention preserve oracle success
while reducing actual model inputs and recovery relative to the stronger
all-root control? Vary reference depth and resolved-root fraction; include a
no-resolved-roots case where the closures coincide. Record cases where extra
structure confuses the small model or a recovery round eliminates savings.
No advantage over the strongest control, or any acceptance regression, refutes
the improvement claim for that regime. A successful result would initially
establish only a reproducible property of this workload and pinned local model.

## Accounting and verification obligations

- Separate transformation correctness from model success. Validate retained
  reference closure and paired-history indistinguishability with an independent
  executable oracle; score actual answers separately, including both members
  of each pair and failure categories.
- Charge all ingestion/compressor model calls, final prompts, generated tokens,
  retrieval requests/results, retries, and repeated prompts. Record non-model
  projection/indexing/retrieval time and archive storage separately. State the
  number of queries over which construction costs are amortized.
- An automatic oracle-directed recovery is an optimistic control, not evidence
  that the model can identify its own missing evidence. Keep no-recovery,
  oracle-recovery, and model-requested recovery outcomes distinct.
- Pin tokenizer, model revision, prompt, generation settings, dataset hash, and
  development/held-out split. Report token budgets separately from measured
  runtime, cache behavior, and energy. One small local model and synthetic QA
  do not establish general agent efficiency.

## Search scope and remaining uncertainty

This was a six-query primary-source audit covering AgentFold/context folding,
LongMemEval, versioned tool observations, conflicting user constraints,
Zep temporal memory, and MemoryAgentBench/prospective-memory terminology.
Author papers and primary implementation descriptions were opened directly;
commercial leaderboards and social posts were not used as evidence. Six closest
sources are retained above. The review is bounded, not exhaustive, and the
absence of an identical benchmark in these sources proves nothing about
originality. The prospective-memory follow-up below addresses the initial
search gap; it does not establish exhaustive coverage.

Status: prior-art collisions supported; experimental benefit untested in this
audit. The next useful action is the frozen, strongest-control comparison.
If positive, broaden the search around the observed effect rather than claiming
novelty for event sourcing, reachability, versioning, or complete accounting.

### Prospective-memory follow-up

Four additional targeted queries covered deferred intentions/cancellation,
historical-state obligations, pending-task compaction, and prospective memory
with versioning. Primary specifications reveal stronger collisions:

| Source | Collision and remaining boundary |
| --- | --- |
| [Beyond Prompts, NeurIPS 2024, Appendix A.5](https://papers.neurips.cc/paper_files/paper/2024/file/4aedf0cba303537fcb6cf948bb41b2df-Paper-Datasets_and_Benchmarks_Track.pdf) | Interleaved tasks already include a delayed obligation to reproduce earlier supplied content at a specified later response. This is older evidence that future obligations can depend on historical content; it is not the particular overwritten-version experiment. |
| [TriggerBench, 2026-06-22, sections 3.2–3.3](https://arxiv.org/html/2606.23459v1) | Tests suspended tasks and latent constraints, with contrastive negative cases formed by inserting turns that resolve a risk or change its logical state. Thus active-versus-resolved obligation contrasts are established. Its described contrasts change the operative state, rather than holding the latest observations and instruction messages identical while varying an old referenced value. |
| [PM-Bench, 2026-07-14, sections 3–4 and Appendix A](https://arxiv.org/html/2607.12385v1) | Explicitly tests pending intentions, completion, cancellation, overrides, rescheduling, prerequisites, hidden-channel queries, and an in-context todo ledger. It counts monitoring queries. The inspected task schema defines due actions against valid intentions and current cues; its dependency errors concern unfinished prerequisite tasks. It does not specify our paired historical-value construction. |
| [Prospective Intention Store (PIS), 2026-09-01, sections 3–4](https://arxiv.org/pdf/2609.01272) | Typed trigger/action/status records, lifecycle patches, pending-row filtering, and small-model evaluation directly overlap. Section 4.4 excludes judge/embed side calls from estimated token totals. The presented schema does not explicitly provide a graph of immutable observation versions. This is a preprint; its results were not independently reproduced here. |
| [StateMemBench/StateMem, 2026-08-20, section 4 and Appendix F](https://arxiv.org/html/2608.19652v1) | Executable event programs include commitments, retractions, stated dependencies, and cases where over-eager invalidation discards an anchored decision. These are more direct collisions than latest-fact updates alone. The inspected description emphasizes operative-state resolution and recomputation; it does not specify the exact same-latest-state pair. |

**Revised distinction:** this search supports no broad originality claim for
preserving pending obligations, lifecycle-aware filtering, small-model memory,
or contrastive state tests. It did not locate the exact paired construction in
the inspected specifications. That is a bounded observation, not proof of
absence; the datasets were not exhaustively audited.

A potentially distinct empirical result would locate a reproducible advantage
or failure boundary for **historically bound obligations after compaction**,
with the latest state and instruction stream controlled. It should survive a
simple typed-store comparator that attaches the required old values directly
to each active obligation, as well as the all-root archive control. This
separates useful historical evidence retention from incidental graph formatting
or deliberate baseline information loss. Charge extraction and recovery in
every arm; supplied references remain an oracle annotation assumption.

Dependency closure and the indistinguishable-input argument remain standard.
A positive result would justify further comparison and dataset inspection,
not calling the mechanism or benchmark original. Publication-level originality
is still unresolved.
