"""Explain ACR1 frame differences on frozen short-block reports.

The comparison starts at the cheapest directional encoder. Each step changes
one rule, re-optimizes, then applies raw fallback. These marginal differences
depend on the order of the steps. Only the original modes are encoded here.
"""
from __future__ import annotations

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

from verify_cache_results import check_row, require

from .cache_format import decode_frame, encode_raw
from .cache_search import DIRECTIONAL, frame_size
from .heldout import K, WINDOWS, _json

ROLLING = ("forward", "reverse")
PINNED = ("pinned-forward", "pinned-reverse")
FIXED = ("LR", "RL")
EDGES = ("prefix", "suffix")
STAGES = ("directional", "rolling", "forced_seed", "pinned", "split",
          "split_tag", "endpoint", "fixed", "adaptive")


def endpoint_cost(data, w, retention, side_bit=False):
    """Minimum forced payload at a given end. Reverse data for the other end.

    Force a four-byte literal first. This costs exactly the same as a pinned
    header and its seed for n <= 64. All source coordinates fit in one byte.
    Subsequent state depends only on the length of the reconstructed prefix.
    """
    n = len(data)
    require(32 <= n <= 64 and w in WINDOWS, "unsupported endpoint configuration")
    require(retention in ("rolling", "pinned", "split"), "unknown retention")
    cost = [0] * (n + 1)
    for end in range(n - 1, K - 1, -1):
        # The endpoint is a prefix. Coalesce adjacent regions before
        # looking for matches that may cross a region boundary.
        if retention == "rolling":
            prefix, tail = 0, K + 2*w
        elif retention == "pinned":
            prefix, tail = K, 2*w
        else:
            prefix, tail = max(K, w), w
        first = max(0, end - tail)
        ranges = [(0, end)] if first <= prefix else [(0, prefix), (first, end)]
        best = n + 3
        for length in range(1, n - end + 1):
            target = data[end:end + length]
            match = length >= 4 and any(data.find(target, l, r) >= 0 for l, r in ranges)
            # A successful match is strictly cheaper than a literal of
            # equal length and leads to the same suffix problem.
            tag = 1 + (length >= (32 if side_bit else 64))
            best = min(best, tag + (1 if match else length) + cost[end + length])
        cost[end] = best
    return 2 + 1 + K + cost[K]


def selected_frame(data, modes, choices):
    """Use complete existing frames. Prefer raw on ties, then the first mode."""
    best = min(choices, key=lambda c: modes[c]["forced_frame_bytes"])
    frame = bytes.fromhex(modes[best]["forced_frame_hex"])
    raw = encode_raw(data)
    if len(raw) <= len(frame):
        best, frame = "raw", raw
    decoded, stats = decode_frame(frame, max_output_size=len(data))
    require(decoded == data, "selected frame does not reproduce its input")
    return best, frame, stats.peak_reference_bytes


def decompose(row):
    data, _ = check_row(row)
    n, w = len(data), row["window"]
    require(32 <= n <= 64 and w in WINDOWS and row["anchor_length"] == K,
            "analysis requires k=m=4, W=2/4/8 and sizes 32 through 64")
    modes = row["modes"]
    raw = row["raw_frame_bytes"]

    def cheapest(names):
        return min(modes[name]["forced_payload_bytes"] for name in names)

    def edge(policy, side_bit=False):
        return min(endpoint_cost(x, w, policy, side_bit) for x in (data, data[::-1]))

    forced = dict(directional=cheapest(DIRECTIONAL), rolling=cheapest(ROLLING),
                  forced_seed=edge("rolling"), pinned=edge("pinned"),
                  split=edge("split"), split_tag=edge("split", True),
                  endpoint=cheapest(EDGES), fixed=cheapest(FIXED),
                  adaptive=cheapest(("anchor",)))
    require(forced["pinned"] == cheapest(PINNED), "pinned optimum disagrees")
    require(forced["split_tag"] + 1 == forced["endpoint"], "endpoint optimum disagrees")
    require(forced["rolling"] <= forced["forced_seed"], "forced first token improved optimum")
    require(forced["adaptive"] <= forced["fixed"] <= forced["endpoint"],
            "invalid optimization hierarchy")
    effective = {key: min(raw, frame_size(n, size)) for key, size in forced.items()}
    effects = {b: effective[b] - effective[a] for a, b in zip(STAGES, STAGES[1:])}
    gap = effective["adaptive"] - effective["directional"]
    require(sum(effects.values()) == gap == -row["metrics"]["gain_vs_all_directional"],
            "cost attribution does not close")

    # The mode byte already distinguishes all eligible decoders. The fixed
    # schedules and adaptive order both serialize as anchor mode.
    selectors = {}
    for label, choices in (("directional", DIRECTIONAL),
                           ("with_fixed", DIRECTIONAL + FIXED),
                           ("with_adaptive", DIRECTIONAL + FIXED + ("anchor",))):
        mode, frame, peak = selected_frame(data, modes, choices)
        require(peak <= row["reference_budget"], "reference budget exceeded")
        selectors[label] = dict(mode=mode, bytes=len(frame), frame_sha256=sha256(frame).hexdigest())
    unrestricted = modes["unrestricted"]["effective_frame_bytes"]
    # This floor keeps the anchor grammar and only removes cache constraints.
    floor = max(0, unrestricted - effective["directional"])
    require(floor <= max(0, gap), "unrestricted optimum exceeds adaptive optimum")
    return dict(file=row["label"], offset=row["offset"], length=n, window=w,
                raw_bytes=raw, forced_payload=forced, effective=effective, changes=effects,
                gap=gap, unrestricted=unrestricted, loss_floor=floor, selectors=selectors)


def summarize(rows):
    stages = {name: sum(r["effective"][name] for r in rows) for name in STAGES}
    changes = {name: sum(r["changes"][name] for r in rows) for name in STAGES[1:]}
    totals = {name: sum(r["selectors"][name]["bytes"] for r in rows)
              for name in ("directional", "with_fixed", "with_adaptive")}
    return dict(rows=len(rows), stages=stages, changes=changes,
                raw=sum(r["raw_bytes"] for r in rows),
                gap=sum(r["gap"] for r in rows), wins=sum(r["gap"] < 0 for r in rows),
                ties=sum(r["gap"] == 0 for r in rows), losses=sum(r["gap"] > 0 for r in rows),
                loss_bytes=sum(max(0, r["gap"]) for r in rows),
                win_bytes=sum(max(0, -r["gap"]) for r in rows),
                loss_floor=sum(r["loss_floor"] for r in rows),
                selectors=totals,
                selected_modes=dict(Counter(r["selectors"]["with_adaptive"]["mode"] for r in rows)),
                adaptive_marginal_bytes=totals["with_fixed"] - totals["with_adaptive"])


def analyze(report, manifest_sha256):
    """Check sampled rows against a trusted manifest digest, then price them.

    Use heldout verify for the additional whole-file and source checks. This
    function needs only the stored sample bytes, plans and frozen manifest.
    """
    plan = report["manifest"]
    require(report["schema"] == "acr1-evaluation-v1" and
            sha256(_json(plan)).hexdigest() == report["manifest_sha256"] == manifest_sha256,
            "manifest or schema mismatch")
    require(plan["windows"] == list(WINDOWS) and plan["anchor_length"] == K
            and plan["min_match"] == 4, "unexpected model configuration")
    expected = [(f["path"], s, w) for f in plan["files"]
                for s in f["fragments"] for w in WINDOWS]
    require(expected and len(expected) == len(report["rows"]), "incomplete matrix")
    results = []
    for row, (name, sample, w) in zip(report["rows"], expected, strict=True):
        require((row["label"], row["window"], row["offset"], row["size"], row["data_sha256"])
                == (name, w, sample["offset"], sample["length"], sample["sha256"]),
                "wrong file, window or sample")
        results.append(decompose(row))
    groups = {}
    for w in WINDOWS:
        group = [r for r in results if r["window"] == w]
        summary = summarize(group)
        source = report["windows"][str(w)]["effective_frame_bytes"]
        for key, original in (("adaptive", "anchor"), ("directional", "best_directional"),
                              ("fixed", "best_fixed")):
            require(summary["stages"][key] == source[original], "different baseline total")
        summary["by_file"] = {f: summarize([r for r in group if r["file"] == f])
                              for f in sorted({r["file"] for r in group})}
        groups[str(w)] = summary
    return dict(schema="acr1-directional-costs-v1", manifest_sha256=manifest_sha256,
                stage_order=STAGES, windows=groups, rows=results)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    parser.add_argument("--manifest-sha256", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    raw = args.report.read_bytes()
    result = analyze(json.loads(raw), args.manifest_sha256)
    result["report_sha256"] = sha256(raw).hexdigest()
    result["analysis_sha256"] = sha256(Path(__file__).read_bytes()).hexdigest()
    with args.output.open("xb") as out:
        out.write(_json(result))
    for w, g in result["windows"].items():
        print(f"W={w}  gap={g['gap']:+d}  marginal adaptive savings={g['adaptive_marginal_bytes']}")


if __name__ == "__main__":
    main()
