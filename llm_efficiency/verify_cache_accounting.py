"""Independently audit every stored token-prefix-cache accounting row.

The expected hit is the longest common token prefix against every prior
request, rounded down to complete cache blocks. No trie or baseline helper
is used. These are simulated token-position counters, not resource timings.
"""
import argparse
import hashlib
import importlib.metadata
import itertools
import json
from pathlib import Path
import platform
import struct


POLICIES = ("pretty_history", "minified_from_start", "pretty_then_minified")
COUNTERS = ("logical_tokens", "cache_hit_tokens", "newly_prefilled_tokens")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def common_prefix(left, right):
    count = 0
    for a, b in zip(left, right):
        if a != b:
            break
        count += 1
    return count


def expected_hit(current, previous, block_size):
    return (max((common_prefix(current, old) for old in previous), default=0)
            // block_size * block_size)


def tokenizer_fingerprint(encoding):
    h = hashlib.sha256()
    for raw, rank in sorted(encoding._mergeable_ranks.items(), key=lambda item: item[1]):
        for part in (b"M", struct.pack(">I", len(raw)), raw, struct.pack(">I", rank)):
            h.update(part)
    for text in sorted(encoding._special_tokens):
        raw = text.encode("utf-8")
        for part in (b"S", struct.pack(">I", len(raw)), raw,
                     struct.pack(">I", encoding._special_tokens[text])):
            h.update(part)
    return h.hexdigest()


def verify(directory):
    import tiktoken

    artifact_bytes = (directory / "results.json").read_bytes()
    result = json.loads(artifact_bytes)
    raw_workload = (directory / "workload.json").read_bytes()
    workload = json.loads(raw_workload)
    require(result["schema"] == "llm-token-prefix-cache-baseline-v1", "wrong artifact schema")
    require(result["workload_sha256"] == sha256(raw_workload), "workload fingerprint mismatch")
    require(result["script_sha256"] == sha256((directory / "baseline.py").read_bytes()),
            "baseline source fingerprint mismatch")
    require(result["frozen_workload"] == workload, "embedded workload differs from file")
    require(result["environment"]["tiktoken"] == importlib.metadata.version("tiktoken"),
            "installed tokenizer version differs from artifact")
    require(workload["snapshot_event_counts"] == list(range(1, 25)), "unexpected snapshot domain")
    require(workload["first_minified_request_in_switch_policy"] == 13, "unexpected switch boundary")
    require(workload["prefix_cache_block_sizes"] == [16, 64, 128], "unexpected cache block domain")
    require(workload["tokenizer_encodings"] == ["cl100k_base", "o200k_base"], "unexpected tokenizer domain")
    require(workload["serialization"]["pretty"] == {"indent": 2, "ensure_ascii": False}
            and workload["serialization"]["minified"] == {"separators": [",", ":"], "ensure_ascii": False},
            "unexpected serialization specification")
    cache_model = result["cache_model"]
    require(cache_model["kind"] == "unbounded_whole_prefix_block_trie"
            and cache_model["partial_blocks_cached"] is False
            and cache_model["independent_cold_start_per_run"] is True
            and cache_model["server_behavior_assumed"] is False,
            "cache model declaration differs from the independently checked model")

    expected_runs = set(itertools.product(workload["tokenizer_encodings"], POLICIES,
                                         workload["prefix_cache_block_sizes"]))
    actual_runs = {}
    for run in result["runs"]:
        key = run["encoding"], run["policy"], run["block_size"]
        require(key not in actual_runs, f"duplicate run: {key}")
        actual_runs[key] = run
    require(set(actual_runs) == expected_runs, "missing or unexpected run")
    fingerprints = {entry["name"]: entry for entry in result["tokenizers"]}
    require(len(fingerprints) == len(result["tokenizers"]) == 2
            and set(fingerprints) == set(workload["tokenizer_encodings"]), "tokenizer metadata domain mismatch")

    checked_rows = 0
    semantic_snapshots = set()
    for encoding_name in workload["tokenizer_encodings"]:
        encoding = tiktoken.get_encoding(encoding_name)
        require(fingerprints[encoding_name]["n_vocab"] == encoding.n_vocab
                and fingerprints[encoding_name]["vocabulary_sha256"] == tokenizer_fingerprint(encoding)
                and fingerprints[encoding_name]["regex_sha256"] == sha256(encoding._pat_str.encode("utf-8")),
                f"tokenizer table fingerprint mismatch: {encoding_name}")
        for policy in POLICIES:
            tokens_by_request = []
            metadata = []
            for request, count in enumerate(workload["snapshot_event_counts"], 1):
                history = workload["events"][:count]
                compact = policy == "minified_from_start" or (policy == "pretty_then_minified" and request >= 13)
                payload = (json.dumps(history, ensure_ascii=False, separators=(",", ":")) if compact
                           else json.dumps(history, ensure_ascii=False, indent=2))
                require(json.loads(payload) == history, "independently rendered JSON lost task data")
                semantic_snapshots.add((policy, request))
                normalized = json.dumps(history, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
                prompt = workload["prompt_prefix"] + payload + workload["prompt_suffix"]
                metadata.append(dict(request=request, event_count=count,
                                     representation="minified" if compact else "pretty",
                                     semantic_sha256=sha256(normalized.encode("utf-8")),
                                     prompt_sha256=sha256(prompt.encode("utf-8"))))
                # Tokenize the entire prompt, preserving tokenizer behavior at boundaries.
                tokens_by_request.append(encoding.encode_ordinary(prompt))
            for block_size in workload["prefix_cache_block_sizes"]:
                run = actual_runs[(encoding_name, policy, block_size)]
                require(len(run["requests"]) == 24, "wrong request count")
                totals = {key: 0 for key in COUNTERS}
                for index, (tokens, row) in enumerate(zip(tokens_by_request, run["requests"])):
                    hit = expected_hit(tokens, tokens_by_request[:index], block_size)
                    expected = {**metadata[index], "logical_tokens": len(tokens), "cache_hit_tokens": hit,
                                "newly_prefilled_tokens": len(tokens) - hit}
                    require(row == expected, f"accounting row mismatch: {(encoding_name, policy, block_size, index + 1)}")
                    for field in COUNTERS:
                        require(type(row[field]) is int, f"counter must be an integer: {field}")
                        totals[field] += expected[field]
                    checked_rows += 1
                require(run["totals"] == totals, f"run totals mismatch: {(encoding_name, policy, block_size)}")
    require(result["semantic_snapshots_checked"] == len(semantic_snapshots) == 72,
            "semantic snapshot count mismatch")

    comparisons = {}
    for comparison in result["comparisons"]:
        key = comparison["encoding"], comparison["policy"], comparison["block_size"]
        require(key not in comparisons, "duplicate comparison")
        comparisons[key] = comparison
    expected_comparisons = set(itertools.product(workload["tokenizer_encodings"], POLICIES[1:],
                                                workload["prefix_cache_block_sizes"]))
    require(set(comparisons) == expected_comparisons, "comparison domain mismatch")
    for (encoding_name, policy, block_size), comparison in comparisons.items():
        base = actual_runs[(encoding_name, "pretty_history", block_size)]["totals"]
        current = actual_runs[(encoding_name, policy, block_size)]["totals"]
        saved = base["logical_tokens"] - current["logical_tokens"]
        change = current["newly_prefilled_tokens"] - base["newly_prefilled_tokens"]
        expected = dict(encoding=encoding_name, policy=policy, block_size=block_size,
                        baseline="pretty_history", logical_tokens_saved=saved,
                        newly_prefilled_token_change=change,
                        fewer_logical_tokens_but_more_new_prefill=saved > 0 and change > 0)
        require(comparison == expected, f"comparison mismatch: {(encoding_name, policy, block_size)}")
    return dict(status="verified", method="Brute-force longest common token prefix against every prior request; floor to complete blocks.",
                runs_verified=len(actual_runs), request_rows_verified=checked_rows,
                semantic_snapshots_verified=len(semantic_snapshots), comparisons_verified=len(comparisons),
                artifact_sha256=sha256(artifact_bytes), workload_sha256=sha256(raw_workload),
                baseline_source_sha256=result["script_sha256"], tokenizers=fingerprints,
                python_recorded=result["environment"]["python"], python_verifier=platform.python_version(),
                limitation="Ideal unbounded full-block prefix-cache token-position counters only. No model quality, FLOPs, latency, energy, billing or live-serving behavior was measured.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", nargs="?", type=Path, default=Path(__file__).parent)
    args = parser.parse_args()
    try:
        report = verify(args.directory)
    except (ValueError, KeyError, TypeError, OSError) as exc:
        parser.exit(1, f"verification failed: {exc}\n")
    print(json.dumps(report, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
