from __future__ import annotations

import argparse
import json
from pathlib import Path

from anchor_compression.search import (
    best_sequential_anchor,
    best_split_anchor,
    exact_forward_parse,
    exact_sequential_parse,
    exact_split_parse,
    midpoint_anchor_start,
)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Exact small-input analysis for anchor-based compression reference models."
    )
    parser.add_argument("input", type=Path)
    parser.add_argument("--offset", type=int, default=0)
    parser.add_argument(
        "--length",
        type=int,
        default=48,
        help="number of bytes to analyze; exact search is intentionally small",
    )
    parser.add_argument("--anchor-length", type=int, default=4)
    parser.add_argument("--min-match", type=int, default=4)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()

    if args.offset < 0:
        parser.error("--offset must be non-negative")
    if args.length < 0:
        parser.error("--length must be non-negative")

    with args.input.open("rb") as source:
        source.seek(args.offset)
        data = source.read(args.length)
    if not data:
        raise SystemExit("selected slice is empty")

    if args.anchor_length > len(data):
        raise SystemExit("anchor length exceeds selected slice")

    midpoint = midpoint_anchor_start(len(data), args.anchor_length)

    result = {
        "input": str(args.input),
        "offset": args.offset,
        "length": len(data),
        "anchor_length": args.anchor_length,
        "forward": exact_forward_parse(
            data,
            min_match=args.min_match,
        ).as_dict(),
        "anchor_sequential_midpoint": exact_sequential_parse(
            data,
            anchor_start=midpoint,
            anchor_length=args.anchor_length,
            min_match=args.min_match,
        ).as_dict(),
        "anchor_sequential_best_anchor": best_sequential_anchor(
            data,
            anchor_length=args.anchor_length,
            min_match=args.min_match,
        ).as_dict(),
        "anchor_split_midpoint": exact_split_parse(
            data,
            anchor_start=midpoint,
            anchor_length=args.anchor_length,
            min_match=args.min_match,
        ).as_dict(),
        "anchor_split_best_anchor": best_split_anchor(
            data,
            anchor_length=args.anchor_length,
            min_match=args.min_match,
        ).as_dict(),
    }

    encoded = json.dumps(result, indent=2, sort_keys=True)
    print(encoded)

    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(encoded + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
