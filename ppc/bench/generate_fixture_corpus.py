#!/usr/bin/env python3

from __future__ import annotations

import argparse
import json
import random
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    parser.add_argument("--size-kib", type=int, default=256)
    args = parser.parse_args()

    args.output.mkdir(parents=True, exist_ok=True)
    size = args.size_kib * 1024

    repeated = (b"compression-research-" * ((size // 21) + 1))[:size]
    (args.output / "repeated.bin").write_bytes(repeated)

    ramp = bytes(range(256))
    (args.output / "ramp.bin").write_bytes(
        (ramp * ((size // len(ramp)) + 1))[:size]
    )

    rng = random.Random(1337)
    (args.output / "random.bin").write_bytes(
        bytes(rng.randrange(256) for _ in range(size))
    )

    lines = []
    total = 0
    i = 0
    while total < size:
        record = {
            "event": "compression_sample",
            "sequence": i,
            "group": i % 16,
            "payload": "alpha-beta-gamma-" + str(i % 8),
            "enabled": i % 3 != 0,
        }
        line = (json.dumps(record, sort_keys=True) + "\n").encode()
        lines.append(line)
        total += len(line)
        i += 1
    (args.output / "structured.jsonl").write_bytes(b"".join(lines)[:size])

    mixed = bytearray()
    while len(mixed) < size:
        mixed.extend(repeated[:4096])
        mixed.extend(bytes(rng.randrange(256) for _ in range(1024)))
        mixed.extend(ramp * 4)
    (args.output / "mixed.bin").write_bytes(bytes(mixed[:size]))


if __name__ == "__main__":
    main()
