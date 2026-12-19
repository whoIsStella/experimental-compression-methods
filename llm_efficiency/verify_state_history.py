"""Replay the frozen state/history artifacts without contacting a model.

Use the same source checkout and installed tokenizer as the run. Ollama
counters are observations. Replay checks their arithmetic and accounting.
"""
import argparse
from collections import defaultdict
import importlib.metadata
import json
import math
from pathlib import Path
import random

from state_history_workload import answer_query
from verify_cache_accounting import require, sha256, tokenizer_fingerprint

POLICIES = ("full", "recent8", "recent_matched", "latest_all_instructions",
            "live_closure", "archive_closure", "typed_store")
MODEL_DIGEST = "f3817196d142eaf72ce79dfebe53dcb20bd21da87ce13e138a8f8e10a866b3a4"
WORKLOAD_DIGEST = "d311430b73a881bb324de5ba46b52f9301abe6ef2aa52b70b701f6ab1f31d6af"
# Frozen request fields except the per-case prompt, compact sorted JSON.
REQUEST_DIGEST = "5b5c54f0bdea6011f43ec13478c77353c97657606ebdfc941f29f1cdd3e2ae3c"
SOURCES = ("baseline.py", "state_history.py", "state_history_typed_store.py",
           "run_state_history.py", "state_history_workload.py", "state_history_workload.json")


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def strict_json(raw):
    def unique(pairs):
        obj = dict(pairs)
        require(len(obj) == len(pairs), "duplicate field")
        return obj

    value = json.loads(raw, object_pairs_hook=unique)
    canonical(value)  # Reject non-finite numbers even in nested records.
    return value


def contexts(events, encoding):
    """Build all seven views via chronological dynamic programming on references."""
    latest, dependencies, resolved = {}, {}, set()
    for event in events:
        key = event["id"]
        if event["kind"] == "observation":
            latest[event["key"]] = key
        elif event["kind"] == "resolve":
            resolved.add(event["requirement"])
        else:
            refs = set(event["refs"])
            dependencies[key] = refs.union(*(dependencies.get(r, ()) for r in refs))
    active = [r for r in dependencies if r not in resolved]
    current = set(latest.values())
    common = current | {e["id"] for e in events if e["kind"] == "resolve"}

    def retain(ids):
        return [e for e in events if e["id"] in ids]

    def view(records):
        return json.dumps({"events": records}, ensure_ascii=False, separators=(",", ":"))

    live = common.union(active, *(dependencies[r] for r in active))
    budget = len(encoding.encode_ordinary(view(retain(live))))
    recent = next(events[i:] for i in range(len(events) + 1)
                  if len(encoding.encode_ordinary(view(events[i:]))) <= budget)
    histories = (events, events[-8:], recent, retain(common.union(dependencies)),
                 retain(live), retain(common.union(dependencies, *dependencies.values())))
    for policy, history in zip(POLICIES[:-1], histories, strict=True):
        yield policy, view(history), [e["id"] for e in history]
    roots = [{"id": r, "bindings": retain(dependencies[r].difference(dependencies))}
             for r in active]
    typed = {"typed_store": {"current": retain(current), "active_requirements": roots}}
    shown = current.union(active, *(dependencies[r].difference(dependencies) for r in active))
    yield "typed_store", json.dumps(typed, ensure_ascii=False, separators=(",", ":")), [
        e["id"] for e in retain(shown)]


def check_row(row, case, policy, text, shown, request, encoding):
    where = f"{case['id']} / {policy}"
    require((row["case_id"], row["policy"], row["archetype"]) ==
            (case["id"], policy, case["archetype"]), f"duplicate, missing or unordered row at {where}")
    prompt = text + "\nQUERY\n" + json.dumps(case["query"], ensure_ascii=False, separators=(",", ":"))
    require(row["prompt"] == prompt and row["shown_event_ids"] == shown, f"projection at {where}")
    require(sha256(prompt.encode()) == row["prompt_sha256"] and
            sha256(canonical(dict(request, prompt=prompt)).encode()) == row["request_sha256"],
            f"request fingerprint at {where}")
    require(row["context_o200k_tokens"] == len(encoding.encode_ordinary(text)), f"tokens at {where}")
    response = row["response"]
    require("failure" not in row and isinstance(response, dict) and response.get("done") is True
            and isinstance(response.get("response"), str), f"unfinished call at {where}")
    for key in ("prompt_eval_count", "eval_count", "prompt_eval_cached_count"):
        n = response[key]
        if n is None and key == "prompt_eval_cached_count":
            continue
        require(type(n) is int and n >= 0, f"{key} at {where}")
    for k in ("request_seconds", "projection_seconds"):
        require(type(row[k]) in (float, int) and math.isfinite(row[k]) and row[k] >= 0, k)
    try:
        parsed = strict_json(response["response"])
        status = "parsed" if isinstance(parsed, dict) and list(parsed) == ["answer"] else "invalid_answer_schema"
    except ValueError:
        parsed, status = None, "invalid_json"
    correct = canonical(parsed) == canonical(case["expected"])
    require(row["correct"] is correct and row["parse_status"] == status and
            canonical(row["answer"]) == canonical(parsed), f"grade at {where}")


def totals(rows):
    groups = defaultdict(list)
    for row in rows:
        groups[row["archetype"]].append(row)
    prompt = sum(r["response"]["prompt_eval_count"] for r in rows)
    output = sum(r["response"]["eval_count"] for r in rows)
    # Match the runner's ordered additions even on Python versions with compensated sum.
    projection_seconds = request_seconds = 0.0
    for row in rows:
        projection_seconds += row["projection_seconds"]
        request_seconds += row["request_seconds"]
    return dict(cases=len(rows), correct=sum(r["correct"] for r in rows),
                unknown=sum(r["answer"] == {"answer": "UNKNOWN"} for r in rows),
                prompt_tokens=prompt, output_tokens=output, input_plus_output_tokens=prompt + output,
                projection_seconds=projection_seconds, request_seconds=request_seconds,
                retained_events=sum(len(r["shown_event_ids"]) for r in rows),
                by_archetype={k: dict(cases=len(v), correct=sum(r["correct"] for r in v))
                              for k, v in groups.items()})


def load_encoding():
    import tiktoken
    require(importlib.metadata.version("tiktoken") == "0.12.0", "tokenizer version mismatch")
    return tiktoken.get_encoding("o200k_base")


def verify(directory):
    require(not (directory / "inflight.json").exists() and (directory / "summary.json").is_file(),
            "interrupted or incomplete run")
    here = Path(__file__).resolve().parent
    summary = strict_json((directory / "summary.json").read_bytes())
    manifest = (directory / "manifest.json").read_bytes()
    raw = (directory / "responses.jsonl").read_bytes()
    require(sha256(manifest) == summary["manifest_sha256"] and
            sha256(raw) == summary["responses_sha256"], "artifact digest mismatch")
    m = strict_json(manifest)
    require(m["schema"] == "state-history-live-v1" and m["model"]["digest"] == MODEL_DIGEST,
            "unexpected model or schema")
    require(m["source_sha256"] == {p: sha256((here / p).read_bytes()) for p in SOURCES} and
            m["source_sha256"]["state_history_workload.json"] == WORKLOAD_DIGEST, "source digest mismatch")
    require(m["cases"] == 24 and m["case_order_seed"] == 20260927 and
            m["policy_order"] == list(POLICIES) and m["expected_calls"] == 168, "protocol mismatch")
    request = dict(model=m["model"]["name"], system=m["system"], think=m["think"], format=m["format"],
                   options=m["options"], stream=False, keep_alive="5m")
    require(sha256(canonical(request).encode()) == REQUEST_DIGEST, "frozen request changed")
    rows = list(map(strict_json, raw.splitlines()))
    require(len(rows) == summary["calls"] == 168 and summary["status"] == "complete", "incomplete matrix")
    encoding = load_encoding()
    require(m["tiktoken"] == "0.12.0" and m["encoding_for_matched_recency"] == "o200k_base"
            and m["matched_recency_vocabulary_sha256"] == tokenizer_fingerprint(encoding)
            and m["matched_recency_regex_sha256"] == sha256(encoding._pat_str.encode()), "tokenizer mismatch")
    cases = strict_json((here / "state_history_workload.json").read_bytes())["cases"]
    random.Random(20260927).shuffle(cases)
    by_policy = defaultdict(list)
    for i, case in enumerate(cases):
        require(canonical(answer_query(case["events"], case["query"])) == canonical(case["expected"]),
                "full-history truth mismatch")
        views = list(contexts(case["events"], encoding))
        for j in range(7):
            policy, text, shown = views[(i+j) % 7]
            row = rows[7*i+j]
            check_row(row, case, policy, text, shown, request, encoding)
            by_policy[policy].append(row)
    stats = {p: totals(r) for p, r in by_policy.items()}
    require(canonical(stats) == canonical(summary["policies"]), "incorrect policy aggregates")
    pairs = {}
    for p in POLICIES[1:]:
        deltas = [a["correct"] - b["correct"]
                  for a, b in zip(by_policy[p], by_policy["full"], strict=True)]
        pairs[p] = dict(wins=deltas.count(1), losses=deltas.count(-1), ties=deltas.count(0),
                        prompt_tokens_saved=stats["full"]["prompt_tokens"] - stats[p]["prompt_tokens"],
                        output_tokens_saved=stats["full"]["output_tokens"] - stats[p]["output_tokens"])
    require(canonical(pairs) == canonical(summary["paired_vs_full"]), "incorrect paired comparisons")
    return dict(calls=len(rows), status="verified", policies=stats, paired_vs_full=pairs)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    print(json.dumps(verify(parser.parse_args().directory), indent=2))
