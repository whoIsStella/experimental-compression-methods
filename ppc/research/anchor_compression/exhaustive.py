from __future__ import annotations

import argparse
import itertools
import json
from collections import Counter

from anchor_compression.search import (
    best_sequential_anchor,
    best_split_anchor,
    exact_forward_parse,
    exact_sequential_parse,
    midpoint_anchor_start,
)


def witness(data: bytes) -> str:
    return data.decode("ascii", errors="replace")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Exhaustive binary-string anchor-based compression structural sweep."
    )
    parser.add_argument("--max-length", type=int, default=8)
    parser.add_argument("--anchor-length", type=int, default=2)
    parser.add_argument("--min-match", type=int, default=2)
    parser.add_argument("--output")
    args = parser.parse_args()

    if args.max_length < args.anchor_length:
        raise SystemExit("max-length must be >= anchor-length")

    report = {
        "alphabet": ["A", "B"],
        "anchor_length": args.anchor_length,
        "min_match": args.min_match,
        "lengths": [],
    }

    for n in range(args.anchor_length, args.max_length + 1):
        counts = Counter()
        worst_seq_gap = None
        worst_split_gap = None
        biggest_anchor_gain = None
        biggest_prefix_gain = None
        strict_sequential_witness = None
        strict_split_witness = None

        for symbols in itertools.product(b"AB", repeat=n):
            data = bytes(symbols)
            forward = exact_forward_parse(data, min_match=args.min_match)
            sequential = best_sequential_anchor(
                data,
                anchor_length=args.anchor_length,
                min_match=args.min_match,
            )
            split = best_split_anchor(
                data,
                anchor_length=args.anchor_length,
                min_match=args.min_match,
            )

            prefix_parse = exact_sequential_parse(
                data,
                anchor_start=0,
                anchor_length=args.anchor_length,
                min_match=args.min_match,
            )

            midpoint = midpoint_anchor_start(n, args.anchor_length)
            midpoint_parse = exact_sequential_parse(
                data,
                anchor_start=midpoint,
                anchor_length=args.anchor_length,
                min_match=args.min_match,
            )

            seq_delta = sequential.phrase_equivalent_count - forward.phrase_count
            split_delta = split.phrase_equivalent_count - forward.phrase_count
            anchor_gain = (
                midpoint_parse.phrase_equivalent_count
                - sequential.phrase_equivalent_count
            )
            prefix_gain = (
                prefix_parse.phrase_equivalent_count
                - sequential.phrase_equivalent_count
            )

            counts[
                "seq_better" if seq_delta < 0 else "seq_equal" if seq_delta == 0 else "seq_worse"
            ] += 1
            counts[
                "split_better" if split_delta < 0 else "split_equal" if split_delta == 0 else "split_worse"
            ] += 1

            if seq_delta < 0 and strict_sequential_witness is None:
                strict_sequential_witness = {
                    "string": witness(data),
                    "forward": forward.phrase_count,
                    "mo": sequential.phrase_equivalent_count,
                    "anchor": sequential.anchor_start,
                }
            if split_delta < 0 and strict_split_witness is None:
                strict_split_witness = {
                    "string": witness(data),
                    "forward": forward.phrase_count,
                    "mo": split.phrase_equivalent_count,
                    "anchor": split.anchor_start,
                }

            seq_candidate = {
                "gap": seq_delta,
                "string": witness(data),
                "forward": forward.phrase_count,
                "mo": sequential.phrase_equivalent_count,
                "anchor": sequential.anchor_start,
            }
            if worst_seq_gap is None or seq_delta > worst_seq_gap["gap"]:
                worst_seq_gap = seq_candidate

            split_candidate = {
                "gap": split_delta,
                "string": witness(data),
                "forward": forward.phrase_count,
                "mo": split.phrase_equivalent_count,
                "anchor": split.anchor_start,
                "parallel_span": split.ideal_parallel_phrase_span,
            }
            if worst_split_gap is None or split_delta > worst_split_gap["gap"]:
                worst_split_gap = split_candidate

            anchor_candidate = {
                "gain": anchor_gain,
                "string": witness(data),
                "midpoint_cost": midpoint_parse.phrase_equivalent_count,
                "best_cost": sequential.phrase_equivalent_count,
                "midpoint_anchor": midpoint,
                "best_anchor": sequential.anchor_start,
            }
            if biggest_anchor_gain is None or anchor_gain > biggest_anchor_gain["gain"]:
                biggest_anchor_gain = anchor_candidate

            prefix_candidate = {
                "gain": prefix_gain,
                "string": witness(data),
                "prefix_cost": prefix_parse.phrase_equivalent_count,
                "best_cost": sequential.phrase_equivalent_count,
                "best_anchor": sequential.anchor_start,
            }
            if biggest_prefix_gain is None or prefix_gain > biggest_prefix_gain["gain"]:
                biggest_prefix_gain = prefix_candidate

        report["lengths"].append(
            {
                "length": n,
                "strings": 2**n,
                "counts": dict(counts),
                "worst_sequential_gap": worst_seq_gap,
                "worst_split_gap": worst_split_gap,
                "biggest_anchor_gain": biggest_anchor_gain,
                "biggest_prefix_gain": biggest_prefix_gain,
                "first_strict_sequential_witness": strict_sequential_witness,
                "first_strict_split_witness": strict_split_witness,
            }
        )

    encoded = json.dumps(report, indent=2, sort_keys=True)
    print(encoded)
    if args.output:
        with open(args.output, "w", encoding="utf-8") as handle:
            handle.write(encoded + "\n")


if __name__ == "__main__":
    main()
