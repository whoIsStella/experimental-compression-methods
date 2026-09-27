"""Token counts and an explicit unbounded whole-prefix block-cache simulation."""

import argparse
import hashlib
import importlib.metadata
import json
from pathlib import Path
import platform


POLICIES = ("pretty_history", "minified_from_start", "pretty_then_minified")


class PrefixBlockCache:
    """Retain complete prefix blocks from every previous request in a trie.

    A matching block counts only if every preceding block also matches along
    the same trie path. Partial trailing blocks are never cached. This model
    has no eviction, capacity limit, expiration, billing, or latency model.
    """

    def __init__(self, block_size):
        if type(block_size) is not int or block_size < 1:
            raise ValueError("block_size must be a positive integer")
        self.block_size = block_size
        self.root = {}

    def observe(self, tokens):
        blocks = [tuple(tokens[start:start + self.block_size])
                  for start in range(0, len(tokens) - self.block_size + 1, self.block_size)]
        node = self.root
        hit = 0
        for block in blocks:
            child = node.get(block)
            if child is None:
                break
            hit += self.block_size
            node = child
        node = self.root
        for block in blocks:
            node = node.setdefault(block, {})
        return {"logical_tokens": len(tokens), "cache_hit_tokens": hit,
                "newly_prefilled_tokens": len(tokens) - hit}


def canonical_json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def digest_bytes(value):
    return hashlib.sha256(value).hexdigest()


def prepare_requests(workload, policy):
    if policy not in POLICIES:
        raise ValueError("unknown policy")
    requests = []
    for request_number, count in enumerate(workload["snapshot_event_counts"], 1):
        if not 0 <= count <= len(workload["events"]):
            raise ValueError("snapshot outside frozen event history")
        history = workload["events"][:count]
        compact = (policy == "minified_from_start" or
                   (policy == "pretty_then_minified" and
                    request_number >= workload["first_minified_request_in_switch_policy"]))
        representation = "minified" if compact else "pretty"
        formatting = dict(workload["serialization"][representation])
        payload = json.dumps(history, **formatting)
        # Reparse every representation independently of the renderer's output.
        restored = json.loads(payload)
        if restored != history:
            raise AssertionError("serialization changed snapshot JSON semantics")
        prompt = workload["prompt_prefix"] + payload + workload["prompt_suffix"]
        requests.append({"request": request_number, "event_count": count,
                         "representation": representation, "prompt": prompt,
                         "json_payload": payload,
                         "semantic_sha256": digest_bytes(canonical_json(restored).encode("utf-8"))})
    return requests


def vocabulary_hash(encoding):
    """Fingerprint the installed tokenizer tables under the recorded scheme."""
    digest = hashlib.sha256()
    for token, rank in sorted(encoding._mergeable_ranks.items(), key=lambda item: item[1]):
        digest.update(b"M" + len(token).to_bytes(4, "big") + token + rank.to_bytes(4, "big"))
    for token, rank in sorted(encoding._special_tokens.items()):
        raw = token.encode("utf-8")
        digest.update(b"S" + len(raw).to_bytes(4, "big") + raw + rank.to_bytes(4, "big"))
    return digest.hexdigest()


def measure(workload_path):
    import tiktoken

    raw_workload = Path(workload_path).read_bytes()
    workload = json.loads(raw_workload)
    requests = {policy: prepare_requests(workload, policy) for policy in POLICIES}
    for number in range(len(requests[POLICIES[0]])):
        semantic_hashes = {requests[policy][number]["semantic_sha256"] for policy in POLICIES}
        if len(semantic_hashes) != 1:
            raise AssertionError("policies disagree about snapshot semantics")
    artifact = {
        "schema": "llm-token-prefix-cache-baseline-v1",
        "scope": "Synthetic plain-text prompt tokenization and cache accounting only; no model requests.",
        "environment": {"python": platform.python_version(),
                        "tiktoken": importlib.metadata.version("tiktoken")},
        "script_sha256": digest_bytes(Path(__file__).read_bytes()),
        "workload_sha256": digest_bytes(raw_workload),
        "frozen_workload": workload,
        "semantic_snapshots_checked": sum(len(items) for items in requests.values()),
        "cache_model": {
            "kind": "unbounded_whole_prefix_block_trie",
            "reuse_scope": "all previous requests within this policy, encoding, and block-size run",
            "partial_blocks_cached": False,
            "independent_cold_start_per_run": True,
            "newly_prefilled_definition": "logical_tokens minus cache_hit_tokens; includes uncached partial tails",
            "server_behavior_assumed": False,
        },
        "tokenization": {
            "method": "tiktoken Encoding.encode_ordinary(prompt); no chat envelope or generated output",
            "vocabulary_hash_scheme": "sha256 over mergeable tokens in rank order, then special tokens in name order; each item is M/S byte, uint32 big-endian byte length, token bytes, uint32 big-endian rank",
        },
        "tokenizers": [], "runs": [], "comparisons": [],
    }
    for name in workload["tokenizer_encodings"]:
        encoding = tiktoken.get_encoding(name)
        artifact["tokenizers"].append({"name": name, "n_vocab": encoding.n_vocab,
                                       "vocabulary_sha256": vocabulary_hash(encoding),
                                       "regex_sha256": digest_bytes(encoding._pat_str.encode("utf-8"))})
        for policy in POLICIES:
            encoded = [(item, encoding.encode_ordinary(item["prompt"])) for item in requests[policy]]
            for block_size in workload["prefix_cache_block_sizes"]:
                cache = PrefixBlockCache(block_size)
                rows = []
                for item, tokens in encoded:
                    accounting = cache.observe(tokens)
                    if accounting["logical_tokens"] != (accounting["cache_hit_tokens"]
                                                        + accounting["newly_prefilled_tokens"]):
                        raise AssertionError("cache accounting does not conserve token count")
                    rows.append({"request": item["request"], "event_count": item["event_count"],
                                 "representation": item["representation"],
                                 "semantic_sha256": item["semantic_sha256"],
                                 "prompt_sha256": digest_bytes(item["prompt"].encode("utf-8")),
                                 **accounting})
                totals = {field: sum(row[field] for row in rows)
                          for field in ("logical_tokens", "cache_hit_tokens", "newly_prefilled_tokens")}
                artifact["runs"].append({"encoding": name, "policy": policy,
                                         "block_size": block_size, "requests": rows, "totals": totals})
        for block_size in workload["prefix_cache_block_sizes"]:
            by_policy = {run["policy"]: run["totals"] for run in artifact["runs"]
                         if run["encoding"] == name and run["block_size"] == block_size}
            base = by_policy["pretty_history"]
            for policy in POLICIES[1:]:
                current = by_policy[policy]
                logical_saved = base["logical_tokens"] - current["logical_tokens"]
                prefill_change = current["newly_prefilled_tokens"] - base["newly_prefilled_tokens"]
                artifact["comparisons"].append({
                    "encoding": name, "block_size": block_size, "baseline": "pretty_history",
                    "policy": policy, "logical_tokens_saved": logical_saved,
                    "newly_prefilled_token_change": prefill_change,
                    "fewer_logical_tokens_but_more_new_prefill": logical_saved > 0 and prefill_change > 0,
                })
    return artifact


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workload", type=Path, default=Path(__file__).with_name("workload.json"))
    parser.add_argument("--output", type=Path, default=Path(__file__).with_name("results.json"))
    args = parser.parse_args()
    artifact = measure(args.workload)
    args.output.write_text(json.dumps(artifact, indent=2, ensure_ascii=False) + "\n")
    print(json.dumps({"output": str(args.output), "comparisons": artifact["comparisons"]}, indent=2))


if __name__ == "__main__":
    main()
