# Prepared checkpoint: state/history LLM experiment

Status: **paused before scored inference**. Resume only when requested.

- Frozen data: 24 cases, 768 events, four exact paired-history collisions.
- Seven controls are implemented, including all-root archive retention and a materialized typed-store control.
- A dry run prepared all 168 case/policy contexts without model calls. The workload regenerates exactly. The response audit tests use simulated calls only.
- Independent checks establish representation sufficiency for the declared query classes, not LLM answer accuracy.
- No scored model batch or background research process is running. One separate JSON arithmetic smoke request succeeded; it is not an experimental result.
- Prior-art review identifies substantial collisions. Originality and task-quality benefits remain unresolved.

## Resume

First inspect repository state, rerun the local tests if the source changed, and confirm the installed local model digest matches the experiment contract. Do not modify the frozen workload or settings after inspecting answers.

From repository root, the next scored action is:

```sh
python llm_efficiency/run_state_history.py --output-dir llm_efficiency/state_history_results/qwen35-08b-v1
```

This will make 168 local requests. The output directory must not already exist. If an earlier process was interrupted, check its actual process/tool handle and completed rows before starting anything else; do not duplicate a live run.

## Check completed responses offline

Run `python llm_efficiency/verify_state_history.py OUTPUT_DIR` with the same
source checkout and tokenizer as the run. The verifier rejects incomplete
runs, rebuilds all seven views, checks the exact prompts and grades, and
recomputes policy totals and paired differences against full history. The
reported token counters are observations from the server. The audit checks
their accounting. There is no scored model result yet.

An interrupted request leaves a marker. Where the runner can catch the
failure, it writes the error and any available response before stopping.
Keep these files. Never combine partial runs into a scored result.

To check the failure paths and the simulated matrix without model calls,
run `python -m unittest discover -s llm_efficiency -p test_state_history_audit.py`.

The full objective remains open. Definitions of the requested A/B/C/D directions are still pending in the conversation; do not invent them.
