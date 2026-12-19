"""R1 instrumentation around the unchanged exact phrase-cost oracle.

All non-cost metrics concern deterministic representatives, not extrema over
all tied optimal parses. Output one summary and compressed raw file per input length.
"""
from __future__ import annotations

import argparse
from collections import Counter
from fractions import Fraction
import gzip
import hashlib
import itertools
import json
from pathlib import Path
import platform
import subprocess
import time

from .search import exact_forward_parse, exact_sequential_parse, exact_split_parse

MODEL_VERSION = "ppc-mo-unit-phrase-v1"
SCHEMA_VERSION = 1


def representatives(data, k, minimum):
    options = dict(anchor_length=k, min_match=minimum)
    seqs = [exact_sequential_parse(data, anchor_start=a, **options)
            for a in range(len(data) - k + 1)]
    splits = [exact_split_parse(data, anchor_start=a, **options)
              for a in range(len(data) - k + 1)]
    mid = (len(data) - k) / 2
    seq = min(seqs, key=lambda p: (p.phrase_equivalent_count, p.max_reference_depth(),
                                   p.frontier_switches, abs(p.anchor_start - mid), p.anchor_start))
    split = min(splits, key=lambda p: (p.phrase_equivalent_count, p.ideal_parallel_phrase_span,
                                       p.max_reference_depth, abs(p.anchor_start - mid), p.anchor_start))
    return seq, split, seqs, splits


def metadata_bits(phrases, n, *, anchor_length=0, split=False):
    """Illustrative fixed-field sensitivity, not a wire format or byte optimum.

    n,k externally known; byte literals; kind bit; source and length each w bits
    (length-1); MO anchor start w bits; sequential side bit per extension;
    split left phrase count w bits. No alignment, framing, checksums or entropy.
    """
    w = max(1, (n - 1).bit_length())
    return (8 * anchor_length + (w if anchor_length else 0)
            + (w if split else 0)
            + sum(1 + (8 if p.kind == "literal" else 2 * w)
                  + bool(anchor_length and not split) for p in phrases))


def measure(data, k=2, minimum=2):
    n = len(data)
    forward = exact_forward_parse(data, min_match=minimum)
    seq, split, seqs, splits = representatives(data, k, minimum)
    sc = [p.phrase_equivalent_count for p in seqs]
    pc = [p.phrase_equivalent_count for p in splits]
    f, s, p = forward.phrase_count, min(sc), min(pc)
    if any(x > y for x, y in zip(sc, pc, strict=True)):
        raise ValueError("split cost below the sequential optimum")
    if sc[0] != pc[0] or (k <= minimum and sc[0] != f):
        raise ValueError("prefix costs disagree with the model")
    mid = (n - k) // 2
    bits_f = metadata_bits(forward.phrases, n)
    bits_s = metadata_bits(seq.phrases, n, anchor_length=k)
    bits_p = metadata_bits(split.left_phrases + split.right_phrases, n,
                           anchor_length=k, split=True)
    row = {
        "string": data.decode("ascii"), "forward": f, "sequential": s, "split": p,
        "seq_gain": f - s, "split_gain": f - p,
        "seq_midpoint_regret": sc[mid] - s, "split_midpoint_regret": pc[mid] - p,
        "seq_prefix_gain": sc[0] - s, "split_prefix_gain": pc[0] - p,
        "split_gap": p - s,
        "max_fixed_anchor_split_gap": max(y - x for x, y in zip(sc, pc)),
        "seq_anchor": seq.anchor_start, "split_anchor": split.anchor_start,
        "seq_cost_by_anchor": sc, "split_cost_by_anchor": pc,
        "seq_depth": seq.max_reference_depth(), "split_depth": split.max_reference_depth,
        "seq_switches": seq.frontier_switches,
        "split_span": split.ideal_parallel_phrase_span,
        "split_work": split.sequential_phrase_span,
        "split_parallelism": split.structural_parallelism,
        "seq_fixed_representative_max_depth": max(x.max_reference_depth() for x in seqs),
        "split_fixed_representative_max_depth": max(x.max_reference_depth for x in splits),
        "seq_fixed_representative_max_switches": max(x.frontier_switches for x in seqs),
        "metadata_forward_bits": bits_f, "metadata_seq_bits": bits_s,
        "metadata_split_bits": bits_p,
        "seq_saving_erased_by_metadata": int(f > s and bits_s >= bits_f),
        "split_saving_erased_by_metadata": int(f > p and bits_p >= bits_f),
    }
    return row


METRICS = (
    "seq_gain", "split_gain", "seq_midpoint_regret", "split_midpoint_regret",
    "seq_prefix_gain", "split_prefix_gain", "split_gap", "max_fixed_anchor_split_gap",
    "seq_depth", "split_depth", "seq_switches", "split_span", "split_parallelism",
    "seq_fixed_representative_max_depth", "split_fixed_representative_max_depth",
    "seq_fixed_representative_max_switches", "seq_saving_erased_by_metadata",
    "split_saving_erased_by_metadata",
)


def summarize(rows):
    hist = {key: Counter() for key in METRICS}
    first = {key: {} for key in METRICS}
    total = 0
    for row in rows:
        total += 1
        for key in METRICS:
            value = row[key]
            # Exact rational keys, no float grouping for the parallelism ratio.
            if key == "split_parallelism":
                value = str(Fraction(row["split_work"], row["split_span"]))
            hist[key][value] += 1
            first[key].setdefault(value, row["string"])
    metrics = {}
    for key in METRICS:
        ordered = sorted(hist[key], key=Fraction)
        metrics[key] = {
            "histogram": {str(v): hist[key][v] for v in ordered},
            "first_witness_by_value": {str(v): first[key][v] for v in ordered},
            "max": ordered[-1], "max_witness": first[key][ordered[-1]],
        }
    counts = {}
    for name in ("seq", "split"):
        for outcome in ("better", "equal", "worse"):
            counts[f"{name}_{outcome}"] = sum(count for gain, count in hist[f"{name}_gain"].items()
                if (gain > 0 if outcome == "better" else gain == 0 if outcome == "equal" else gain < 0))
    return {"strings": total, "counts": counts, "metrics": metrics}


def provenance(k, minimum, max_length):
    root = Path(__file__).resolve().parents[3]
    sources = sorted(Path(__file__).parent.glob("*.py"))
    return {
        "schema_version": SCHEMA_VERSION, "model_version": MODEL_VERSION,
        "alphabet": ["A", "B"], "anchor_length": k, "min_match": minimum,
        "max_match": None, "max_length": max_length,
        "commit_sha": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True).strip(),
        "source_sha256": {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest() for p in sources},
        "python": platform.python_version(), "platform": platform.platform(),
        "selection": "Existing BFS representative per anchor; existing best-anchor tie breaks. Secondary metrics are not globally optimized.",
        "metadata_model": "n,k known; w=max(1,ceil(log2(n))); literal=1+8 bits; match=1+2w bits; MO raw anchor=8k+w; seq side=1 bit/extension; split stream-count=w bits. Rescore selected parses only.",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--max-length", type=int, default=12)
    parser.add_argument("--min-length", type=int)
    parser.add_argument("--anchor-length", type=int, default=2)
    parser.add_argument("--min-match", type=int, default=2)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    low = args.min_length if args.min_length is not None else args.anchor_length
    if not 1 <= args.anchor_length <= low <= args.max_length or args.min_match < 1:
        parser.error("require 1 <= anchor-length <= min-length <= max-length and min-match >= 1")
    args.output_dir.mkdir(parents=True, exist_ok=True)
    config = provenance(args.anchor_length, args.min_match, args.max_length)
    for n in range(low, args.max_length + 1):
        started = time.perf_counter()
        raw_path = args.output_dir / f"n{n:02d}.jsonl.gz"
        summary_path = args.output_dir / f"n{n:02d}.json"
        if raw_path.exists() or summary_path.exists():
            parser.error(f"refusing to overwrite existing n={n} results")
        # Stream rows into both the raw artifact and summary, keeping memory bounded.
        with raw_path.open("wb") as handle, gzip.GzipFile(fileobj=handle, mode="wb", mtime=0, filename="") as raw:
            def rows():
                for symbols in itertools.product(b"AB", repeat=n):
                    row = measure(bytes(symbols), args.anchor_length, args.min_match)
                    raw.write((json.dumps(row, sort_keys=True) + "\n").encode())
                    yield row
            summary = summarize(rows())
        summary.update(config)
        summary.update(length=n, elapsed_seconds=time.perf_counter() - started,
                       raw_file=raw_path.name, raw_sha256=hashlib.sha256(raw_path.read_bytes()).hexdigest())
        summary_path.write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n")
        print(json.dumps({"length": n, "seconds": summary["elapsed_seconds"], **summary["counts"]}), flush=True)


if __name__ == "__main__":
    main()
