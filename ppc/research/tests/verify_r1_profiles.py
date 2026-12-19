#!/usr/bin/env python3
"""Recompute every frozen R1 phrase cost independently using Python and NumPy.

Run from the repository root with python3 ppc/research/tests/verify_r1_profiles.py
or pass the path to ppc/research/results. The checker reads the data only.
It covers binary inputs, minimum match 2, unlimited nonoverlapping matches,
and the three published sweeps. It does not assess byte costs or timing.
"""
import argparse
import gzip
import hashlib
import json
from pathlib import Path

import numpy as np

SWEEPS = {1: 10, 2: 16, 3: 10}
SYMBOLS = str.maketrans("01", "AB")


def require(condition, location):
    if not condition:
        raise ValueError(f"R1 check failed at {location}")


def interval_costs(n):
    """Each vector indexes every length-n string in lexicographic order.

    A state [i, j) contains the decoded bytes. Every extension increases
    the width. Process widest intervals first. Both sides may use the
    entire interval for sequential parsing. For the split cost, add two
    separate one-sided optima that can use the seed and their own side.
    """
    words = np.arange(1 << n, dtype=np.uint32)
    both, left, right = {}, {}, {}
    zero = np.zeros(1 << n, dtype=np.int16)
    infinity = n + 1  # More than the all-literal cost.

    def bits(start, size):
        return (words >> (n - start - size)) & ((1 << size) - 1)

    for width in range(n, -1, -1):
        for i in range(n - width + 1):
            j = i + width
            total = zero.copy() if width == n else zero + infinity
            west = zero.copy() if i == 0 else zero + infinity
            east = zero.copy() if j == n else zero + infinity
            for is_left, available in [(True, i), (False, n - j)]:
                for size in range(1, min(available, max(1, width)) + 1):
                    a, b = (i - size, j) if is_left else (i, j + size)
                    if size == 1:
                        price = 1
                    else:
                        target = bits(a if is_left else j, size)
                        legal = np.zeros(1 << n, dtype=bool)
                        for source in range(i, j - size + 1):
                            legal |= target == bits(source, size)
                        price = np.where(legal, 1, infinity).astype(np.int16)
                    np.minimum(total, both[a, b] + price, out=total)
                    if is_left:
                        np.minimum(west, left[a, b] + price, out=west)
                    else:
                        np.minimum(east, right[a, b] + price, out=east)
            both[i, j], left[i, j], right[i, j] = total, west, east
    return both, left, right


def read_sweep(root, k, n):
    directory = root / f"r1-binary-k{k}-m2"
    meta = json.loads((directory / f"n{n:02}.json").read_text())
    path = directory / f"n{n:02}.jsonl.gz"
    expected = dict(length=n, anchor_length=k, min_match=2, max_match=None,
                    max_length=SWEEPS[k], alphabet=["A", "B"], strings=1 << n,
                    raw_file=path.name, model_version="ppc-mo-unit-phrase-v1")
    for field, value in expected.items():
        require(meta[field] == value, f"{path} field {field}")
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    require(digest == meta["raw_sha256"], f"{path} raw digest")
    with gzip.open(path, "rt", encoding="utf-8") as stream:
        rows = list(map(json.loads, stream))
    require(len(rows) == 1 << n, f"{path} row count")
    require(all(row["string"] == format(i, f"0{n}b").translate(SYMBOLS)
                for i, row in enumerate(rows)), f"{path} domain or order")
    return rows, digest


def verify(root):
    with gzip.open(root / "r1-followup.json.gz", "rt", encoding="utf-8") as f:
        controls = json.load(f)["controls"]
    require([c["length"] for c in controls] == list(range(2, 17)), "follow-up lengths")
    rows_checked = placements = 0
    for n in range(1, max(SWEEPS.values()) + 1):
        seq, left, right = interval_costs(n)
        forward = right[0, 0]
        rev = np.array([int(format(i, f"0{n}b")[::-1], 2) for i in range(1 << n)])
        for k, last in SWEEPS.items():
            if not k <= n <= last:
                continue
            rows, digest = read_sweep(root, k, n)
            where = f"k={k} n={n}"
            require(np.array_equal(forward, [t["forward"] for t in rows]), where + " forward")
            rows_checked += len(rows)
            placements += len(rows) * (n - k + 1)
            for name, prefix in [("sequential", "seq"), ("split", "split")]:
                costs = np.column_stack([
                    k + (seq[i, i + k] if name == "sequential"
                         else left[i, i + k] + right[i, i + k])
                    for i in range(n - k + 1)
                ])
                field = prefix + "_cost_by_anchor"
                require(np.array_equal(costs, [r[field] for r in rows]), where + " " + field)
                best = costs.min(axis=1)
                require(np.array_equal(best, [r[name] for r in rows]), where + " " + name)
                require(np.array_equal(costs, costs[rev, ::-1]), where + " reversal")
                require(np.array_equal(costs, costs[::-1]), where + " complement")
                if k == 2:
                    control = controls[n - 2]
                    wins = int(np.count_nonzero(best < np.minimum(forward, forward[rev])))
                    require(control["raw_sha256"] == digest, where + " follow-up digest")
                    require(wins == control[name]["strictly_beats_both_directions"],
                            where + " directional comparison")
                    if n == 16:
                        print(name, "wins against forward", int(np.count_nonzero(best < forward)),
                              "wins against both directions", wins)
        print(f"Length {n} passed", flush=True)
    print(json.dumps(dict(rows=rows_checked, anchor_placements=placements,
                          anchor_costs=2 * placements, forward_costs=rows_checked)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("results", nargs="?", type=Path, default=Path("ppc/research/results"))
    verify(parser.parse_args().results)
