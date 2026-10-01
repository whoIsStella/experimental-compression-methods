"""Verify stored ACR1 evidence without rerunning the optimal-parse search.

Checks immutable source provenance, prescribed input coverage, every selected
frame's replay/accounting, stored profile choices, and independently aggregated
statistics. This does not establish optimality of unselected profile entries.
"""
from __future__ import annotations

import argparse
from collections import Counter
import gzip
import hashlib
import itertools
import json
import math
from pathlib import Path, PurePosixPath
import re
import subprocess

from anchor_compression.cache_format import decode_frame

MODEL = "resident-cache-byte-v1"
MODES = ("anchor", "prefix", "midpoint", "suffix", "LR", "RL", "unrestricted",
         "forward", "reverse", "pinned-forward", "pinned-reverse")
PROFILE_KEYS = ("anchor", "LR", "RL", "unrestricted")
METRICS = ("gain_vs_rolling", "gain_vs_all_directional", "adaptive_gain_vs_fixed",
           "forced_adaptive_gain_vs_fixed", "cache_penalty", "forced_cache_penalty",
           "gain_vs_prefix", "gain_vs_midpoint")
FROZEN_NAMES = {f"n{n:02}" for n in range(4, 13)} | {f"families-w{w}" for w in (0, 2, 4)}
REQUIRED_SOURCES = {
    "ppc/research/anchor_compression/cache_experiment.py",
    "ppc/research/anchor_compression/cache_format.py",
    "ppc/research/anchor_compression/cache_search.py",
    "ppc/docs/resident-cache-experiment.md",
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def integer(value, name, minimum=0):
    require(type(value) is int and value >= minimum, f"invalid {name}")
    return value


def varint_size(value):
    return max(1, (value.bit_length() + 6) // 7)


def frame_size(size, payload):
    return 8 + varint_size(size) + varint_size(payload) + payload


def read_uint(data, pos):
    """Independent structural parser; replay separately enforces canonicality."""
    value = 0
    shift = 0
    while True:
        require(pos < len(data) and shift < 70, "invalid frame varint")
        byte = data[pos]
        pos += 1
        value += (byte & 127) << shift
        if byte < 128:
            return value, pos
        shift += 7


def inspect_frame(encoded):
    require(encoded[:4] == b"ACR1", "wrong frame magic")
    size, pos = read_uint(encoded, 4)
    payload_length, pos = read_uint(encoded, pos)
    pos += 4
    require(pos + payload_length == len(encoded), "wrong payload extent")
    payload = memoryview(encoded)[pos:]
    mode = payload[0]
    pos = 1
    if mode in (1, 2):
        anchor, pos = read_uint(payload, pos)
    if mode not in (3, 4):
        seed, pos = read_uint(payload, pos)
    else:
        seed = 0
    parameter, pos = read_uint(payload, pos)
    if mode in (3, 5):
        anchor = 0
    elif mode in (4, 6):
        anchor = size - seed
    pos += seed
    sides = []
    while pos < len(payload):
        token, pos = read_uint(payload, pos)
        if mode in (1, 2):
            length, tag = token >> 2, token & 3
            side, match = tag & 1, tag >= 2
        else:
            length, match = token >> 1, bool(token & 1)
            side = int(mode in (3, 5))
        sides.append(side)
        if match:
            _, pos = read_uint(payload, pos)
        else:
            pos += length
    require(pos == len(payload), "token extent mismatch")
    return dict(size=size, payload_length=payload_length, mode=mode,
                anchor=anchor, seed=seed, parameter=parameter, sides=sides)


def expected_families():
    """Reconstruct the frozen documented inputs without importing the runner."""
    cases = {}
    for n in (16, 32, 64):
        cases[f"unary-{n}"] = bytes([65]) * n
        cases[f"period4-{n}"] = bytes([65, 66, 67, 68]) * (n // 4)
    for text in ("ABBABAAB", "ABBABABAAB"):
        expanded = bytes(byte for char in text for byte in ((65, 66) if char == "A" else (67, 68)))
        for count in (1, 2):
            cases[f"scaled-{text}-repeat{count}"] = expanded * count
    for count in (2, 4):
        cases[f"separated-seed-{count}"] = b"".join(
            bytes([65, 66, 67, 68, *range(128 + 8 * i, 136 + 8 * i)]) for i in range(count))
    cases["interior-seed"] = bytes(range(128, 144)) + b"ABCDABCD" + bytes(range(144, 160))
    for n in (16, 32):
        cases[f"distinct-{n}"] = bytes(range(n))
        cases[f"hash-{n}"] = hashlib.sha256(f"resident-cache-byte-v1:{n}".encode()).digest()[:n]
    return cases


def check_provenance(summary, root, cache, *, data_only=False):
    require(summary["model"] == MODEL and summary["min_match"] == 4, "wrong model/minimum match")
    commit = summary["commit_sha"]
    require(isinstance(commit, str) and re.fullmatch(r"[0-9a-f]{40,64}", commit), "invalid commit hash")
    sources = summary["source_sha256"]
    require(isinstance(sources, dict) and REQUIRED_SOURCES <= set(sources), "missing provenance sources")
    cache_key = (commit, tuple(sorted(sources.items())), data_only)
    if cache_key in cache:
        return cache[cache_key]
    local_matches, local_differences = [], []
    for name, expected_hash in sources.items():
        path = PurePosixPath(name)
        require(not path.is_absolute() and ".." not in path.parts and str(path) == name,
                "unsafe provenance path")
        require(isinstance(expected_hash, str) and re.fullmatch(r"[0-9a-f]{64}", expected_hash),
                f"invalid source digest: {name}")
        if not data_only:
            result = subprocess.run(["git", "cat-file", "blob", f"{commit}:{name}"], cwd=root,
                                    capture_output=True, check=False)
            require(result.returncode == 0, f"recorded source absent from commit: {name}")
            require(hashlib.sha256(result.stdout).hexdigest() == expected_hash,
                    f"source digest differs from recorded commit: {name}")
        local = root / name
        if local.is_file() and hashlib.sha256(local.read_bytes()).hexdigest() == expected_hash:
            local_matches.append(name)
        else:
            local_differences.append(name)
    require("ppc/research/anchor_compression/cache_format.py" in local_matches,
            "local replay source differs from the recorded experiment version")
    info = dict(commit_sha=commit, source_blobs_verified=0 if data_only else len(sources),
                historical_sources="not checked" if data_only else "verified",
                local_sources_matching=local_matches, local_sources_different=local_differences)
    cache[cache_key] = info
    return info


def check_row(row):
    data = bytes.fromhex(row["data_hex"])
    require(data.hex() == row["data_hex"], "input hex must be canonical")
    require(hashlib.sha256(data).hexdigest() == row["data_sha256"], "input SHA256 mismatch")
    n = integer(row["size"], "input size", 1)
    k = integer(row["anchor_length"], "anchor length", 1)
    w = integer(row["window"], "window")
    require(n == len(data) and k <= n, "input/anchor extent mismatch")
    budget = k + 2 * w
    require(row["reference_budget"] == budget, "row budget mismatch")
    raw = frame_size(n, n + 1)
    require(row["raw_frame_bytes"] == raw, "raw accounting mismatch")
    profiles = row["payload_cost_by_anchor"]
    require(set(profiles) == set(PROFILE_KEYS), "profile keys mismatch")
    for key, profile in profiles.items():
        require(isinstance(profile, list) and len(profile) == n - k + 1, f"profile extent: {key}")
        for cost in profile:
            integer(cost, f"{key} payload cost", 1)
    for index in range(n - k + 1):
        a, lr, rl, un = (profiles[key][index] for key in PROFILE_KEYS)
        require(un <= a <= lr and a <= rl, f"profile control inequality at anchor {index}")
    modes = row["modes"]
    require(set(modes) == set(MODES), "selected mode keys mismatch")
    forced, effective = {}, {}
    for name in MODES:
        record = modes[name]
        encoded = bytes.fromhex(record["forced_frame_hex"])
        require(encoded.hex() == record["forced_frame_hex"], f"noncanonical frame hex: {name}")
        decoded, stats = decode_frame(encoded, max_output_size=n)
        require(decoded == data, f"replay differs from input: {name}")
        parsed = inspect_frame(encoded)
        expected_mode = {"unrestricted": 2, "forward": 3, "reverse": 4,
                         "pinned-forward": 5, "pinned-reverse": 6}.get(name, 1)
        require(parsed["mode"] == expected_mode and parsed["size"] == n, f"frame mode/size: {name}")
        seed = 0 if expected_mode in (3, 4) else k
        parameter = budget if expected_mode in (3, 4) else w
        require(parsed["seed"] == seed and parsed["parameter"] == parameter, f"frame parameters: {name}")
        if name in PROFILE_KEYS:
            anchor = profiles[name].index(min(profiles[name]))
            require(parsed["payload_length"] == profiles[name][anchor], f"best profile cost: {name}")
        elif name in ("prefix", "midpoint", "suffix"):
            anchor = {"prefix": 0, "midpoint": (n - k) // 2, "suffix": n - k}[name]
            require(parsed["payload_length"] == profiles["anchor"][anchor], f"fixed anchor cost: {name}")
        else:
            anchor = 0 if name in ("forward", "pinned-forward") else n - seed
        require(parsed["anchor"] == anchor == record["anchor_start"], f"selected anchor/tie policy: {name}")
        if name == "LR":
            require(parsed["sides"] == sorted(parsed["sides"]), "LR frame violates fixed schedule")
        elif name == "RL":
            require(parsed["sides"] == sorted(parsed["sides"], reverse=True), "RL frame violates fixed schedule")
        payload_bytes = parsed["payload_length"]
        require(record["forced_payload_bytes"] == payload_bytes, f"payload accounting: {name}")
        require(record["forced_frame_bytes"] == len(encoded) == frame_size(n, payload_bytes),
                f"frame accounting: {name}")
        raw_selected = raw <= len(encoded)
        require(type(record["raw_selected"]) is bool and record["raw_selected"] == raw_selected,
                f"raw fallback/tie policy: {name}")
        require(record["effective_frame_bytes"] == min(raw, len(encoded)), f"effective accounting: {name}")
        require(record["output_bytes"] == stats.output_bytes == n, f"output accounting: {name}")
        require(record["phrase_count"] == stats.phrase_count == len(parsed["sides"]), f"phrase count: {name}")
        switches = sum(a != b for a, b in zip(parsed["sides"], parsed["sides"][1:]))
        require(record["frontier_switches"] == switches, f"frontier switches: {name}")
        require(record["forced_peak_reference_bytes"] == stats.peak_reference_bytes, f"forced memory: {name}")
        require(record["effective_peak_reference_bytes"] == (0 if raw_selected else stats.peak_reference_bytes),
                f"effective memory: {name}")
        require(record["reference_budget"] == (None if name == "unrestricted" else budget), f"mode budget: {name}")
        require(stats.peak_reference_bytes <= (n if name == "unrestricted" else budget), f"budget exceeded: {name}")
        forced[name], effective[name] = len(encoded), min(raw, len(encoded))
    metrics = {
        "gain_vs_rolling": min(effective["forward"], effective["reverse"]) - effective["anchor"],
        "gain_vs_all_directional": min(effective[key] for key in ("forward", "reverse", "pinned-forward", "pinned-reverse")) - effective["anchor"],
        "adaptive_gain_vs_fixed": min(effective["LR"], effective["RL"]) - effective["anchor"],
        "forced_adaptive_gain_vs_fixed": min(forced["LR"], forced["RL"]) - forced["anchor"],
        "cache_penalty": effective["anchor"] - effective["unrestricted"],
        "forced_cache_penalty": forced["anchor"] - forced["unrestricted"],
        "gain_vs_prefix": effective["prefix"] - effective["anchor"],
        "gain_vs_midpoint": effective["midpoint"] - effective["anchor"],
    }
    require(row["metrics"] == metrics, "row metrics mismatch")
    require(all(metrics[key] >= 0 for key in METRICS[2:]), "derived control inequality violated")
    return data, metrics


def domain_contract(name, summary):
    binary = re.fullmatch(r"n(\d\d)", name)
    family = re.fullmatch(r"families-w(\d+)", name)
    if binary:
        n = int(binary[1])
        require(4 <= n <= 16, "unsupported binary domain length")
        require(summary["domain"] == "all binary strings" and summary["alphabet"] == ["A", "B"]
                and summary["exhaustive"] is True, "binary domain declaration mismatch")
        require(summary["length"] == n and n <= summary["max_length"] <= 16,
                "binary length declaration mismatch")
        require(summary["anchor_length"] == 4 and summary["window"] == 2,
                "binary parameter declaration mismatch")
        expected = {"".join(chars): "".join(chars).encode() for chars in itertools.product("AB", repeat=n)}
        return expected, "frozen binary" if n <= 12 else "additional binary"
    if family:
        w = int(family[1])
        require(w in (0, 2, 4), "unsupported frozen family window")
        require(summary["domain"] == "predetermined families" and summary["exhaustive"] is False,
                "family domain declaration mismatch")
        require(summary["anchor_length"] == 4 and summary["window"] == w and summary["max_input_length"] == 64,
                "family parameter declaration mismatch")
        return expected_families(), "frozen families"
    if name == "exploratory-mirrors":
        require(summary["domain"] == "exploratory mirrored distinct blocks"
                and summary["exhaustive"] is False and summary["anchor_length"] == 4
                and summary["block_widths"] == [4, 8] and summary["block_counts"] == [1, 2, 3]
                and summary["window_rule"] == "block width", "exploratory mirror configuration mismatch")
        require("ppc/research/anchor_compression/cache_mirrors.py" in summary["source_sha256"],
                "missing exploratory mirror source provenance")
        expected = {}
        for width in (4, 8):
            for count in (1, 2, 3):
                blocks = [bytes(range(i * width, (i + 1) * width)) for i in range(count)]
                expected[f"mirror-q{width}-r{count}"] = b"".join(blocks[::-1]) + bytes(range(128, 132)) + b"".join(blocks)
        return expected, "declared exploratory mirror grid, outside frozen domain"
    require(summary.get("exhaustive") is False and isinstance(summary.get("domain"), str),
            "exploratory artifact must explicitly declare a nonexhaustive domain")
    return None, "exploratory stored rows only"


def verify_run(path, root, provenance_cache, *, data_only=False):
    summary = json.loads(path.read_text())
    name = path.stem
    provenance = check_provenance(summary, root, provenance_cache, data_only=data_only)
    expected, scope = domain_contract(name, summary)
    raw_name = summary["raw_file"]
    require(raw_name == name + ".jsonl.gz", "raw filename mismatch")
    raw_path = path.parent / raw_name
    require(hashlib.sha256(raw_path.read_bytes()).hexdigest() == summary["raw_sha256"], "raw artifact SHA256 mismatch")
    histograms = {key: Counter() for key in METRICS}
    witnesses = {key: {} for key in METRICS}
    mode_totals = {name: dict(effective_frame_bytes_sum=0, forced_frame_bytes_sum=0,
                            raw_selected=0, max_forced_reference_bytes=0) for name in MODES}
    seen = set()
    count = 0
    with gzip.open(raw_path, "rt") as handle:
        for line_number, line in enumerate(handle, 1):
            try:
                row = json.loads(line)
                label = row["label"]
                require(isinstance(label, str), "label must be a string")
                identity = label if expected is not None else (label, row["anchor_length"], row["window"])
                require(identity not in seen, "duplicate input/configuration label")
                seen.add(identity)
                data, metrics = check_row(row)
                if expected is not None:
                    require(label in expected and data == expected[label], "unexpected domain input")
                if name == "exploratory-mirrors":
                    width = int(re.fullmatch(r"mirror-q(4|8)-r[123]", label)[1])
                    require(row["window"] == width, "exploratory mirror window differs from block width")
                for field in ("anchor_length", "window"):
                    if field in summary:
                        require(row[field] == summary[field], f"row/config mismatch: {field}")
                for metric, value in metrics.items():
                    histograms[metric][str(value)] += 1
                    witnesses[metric].setdefault(str(value), label)
                for mode, record in row["modes"].items():
                    total = mode_totals[mode]
                    total["effective_frame_bytes_sum"] += record["effective_frame_bytes"]
                    total["forced_frame_bytes_sum"] += record["forced_frame_bytes"]
                    total["raw_selected"] += int(record["raw_selected"])
                    total["max_forced_reference_bytes"] = max(total["max_forced_reference_bytes"], record["forced_peak_reference_bytes"])
                count += 1
            except (ValueError, KeyError, TypeError, IndexError) as exc:
                raise ValueError(f"{raw_name}:{line_number}: {exc}") from exc
    require(count > 0 and summary["inputs"] == count, "summary input count mismatch")
    if expected is not None:
        require(seen == set(expected), "incomplete prescribed domain coverage")
    calculated = {key: dict(histogram=dict(histograms[key]), first_witness_by_value=witnesses[key]) for key in METRICS}
    require(summary["metrics"] == calculated, "summary metric histograms/witnesses mismatch")
    require(summary["modes"] == mode_totals, "summary mode totals mismatch")
    require(isinstance(summary["elapsed_seconds"], (int, float)) and math.isfinite(summary["elapsed_seconds"])
            and summary["elapsed_seconds"] >= 0, "invalid recorded elapsed time")
    return dict(run=name, scope=scope, rows=count, frames_replayed=count * len(MODES), provenance=provenance)


def verify_directory(directory, *, complete=False, data_only=False):
    root = Path(__file__).resolve().parents[2]
    summaries = sorted(directory.glob("*.json"))
    require(summaries, "no result summaries found")
    names = {path.stem for path in summaries}
    raw_names = {path.name.removesuffix(".jsonl.gz") for path in directory.glob("*.jsonl.gz")}
    require(names == raw_names, "orphaned raw artifact or summary")
    if complete:
        require(FROZEN_NAMES <= names, f"missing frozen runs: {sorted(FROZEN_NAMES - names)}")
    cache = {}
    runs = []
    for path in summaries:
        try:
            runs.append(verify_run(path, root, cache, data_only=data_only))
        except (ValueError, KeyError, TypeError, IndexError, OSError) as exc:
            raise ValueError(f"{path.name}: {exc}") from exc
    frozen = [run for run in runs if run["run"] in FROZEN_NAMES]
    frozen_rows = sum(run["rows"] for run in frozen)
    full = FROZEN_NAMES <= names and frozen_rows == 8227
    if complete:
        require(full and len(frozen) == 12, "frozen full-domain count must be 8,227 rows in 12 files")
    return dict(status="data_verified" if data_only else "verified",
                historical_sources="not checked" if data_only else "verified", scope="complete frozen domain" if full else "available artifact subset",
                frozen_rows=frozen_rows, total_rows=sum(run["rows"] for run in runs),
                frames_replayed=sum(run["frames_replayed"] for run in runs), runs=runs,
                limitation="Finite artifact integrity, replay, stored profile selection and summary verification; no re-solving or proof of global optimality.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--complete", action="store_true", help="require all 12 frozen-domain files and 8,227 rows")
    parser.add_argument("--data-only", action="store_true",
                        help="check data and the replay implementation hash without historical Git source objects")
    args = parser.parse_args()
    try:
        result = verify_directory(args.directory, complete=args.complete, data_only=args.data_only)
    except (ValueError, OSError) as exc:
        parser.exit(1, f"verification failed: {exc}\n")
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
