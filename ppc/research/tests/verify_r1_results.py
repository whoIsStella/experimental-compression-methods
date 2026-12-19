"""Check the three published R1 sweeps and re-solve selected witnesses.

By default every published input length and both files for each length are
required. Use --allow-subset explicitly to check individual archived pairs.
"""
import argparse
from collections import Counter
from fractions import Fraction
import gzip
import hashlib
import io
import json
from pathlib import Path
import time

from anchor_compression.characterize import METRICS
from test_anchor_oracle import recurrence


# The frozen domain is an external contract, not inferred from the files found.
SWEEPS = {1: 10, 2: 16, 3: 10}
ALPHABET = str.maketrans("01", "AB")
GAIN_METRICS = ("seq_gain", "split_gain", "split_gap")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def inventory(root, allow_subset):
    expected = {f"r1-binary-k{k}-m2": k for k in SWEEPS}
    found = {p.name for p in root.glob("r1-binary-*")}
    require(found, "no sweep directories found")
    require(found <= expected.keys(), "unexpected sweep directory")
    require(allow_subset or found == expected.keys(),
            f"missing sweeps: {sorted(expected.keys() - found)}")
    for directory in sorted(found):
        k = expected[directory]
        folder = root / directory
        lengths = {f"n{n:02d}": n for n in range(k, SWEEPS[k] + 1)}
        summaries = {p.stem for p in folder.glob("n*.json")}
        raw = {p.name.removesuffix(".jsonl.gz") for p in folder.glob("n*.jsonl.gz")}
        require(summaries and raw == summaries, f"{directory}: missing summary or raw file")
        require(summaries <= lengths.keys(), f"{directory}: unexpected length")
        require(allow_subset or summaries == lengths.keys(), f"{directory}: missing lengths")
        for stem in sorted(summaries):
            yield folder / f"{stem}.json", k, lengths[stem]


def check_row(row, k, n):
    """Check relationships between stored values independently of the summaries."""
    for field in (*METRICS, "forward", "sequential", "split", "seq_anchor", "split_anchor",
                  "split_work", "metadata_forward_bits", "metadata_seq_bits", "metadata_split_bits"):
        if field != "split_parallelism":
            require(type(row[field]) is int, f"invalid integer {field}")
    forward = row["forward"]
    require(1 <= forward <= n, "invalid forward cost")
    seq, split = row["seq_cost_by_anchor"], row["split_cost_by_anchor"]
    for prefix, costs, best in (("seq", seq, row["sequential"]), ("split", split, row["split"])):
        require(isinstance(costs, list) and len(costs) == n - k + 1, "wrong profile length")
        require(all(type(x) is int and k <= x <= n for x in costs), "invalid profile cost")
        anchor = row[f"{prefix}_anchor"]
        require(0 <= anchor < len(costs) and costs[anchor] == best == min(costs),
                f"{prefix} optimum or chosen anchor mismatch")
        require(row[f"{prefix}_gain"] == forward - best, "forward gain mismatch")
        require(row[f"{prefix}_prefix_gain"] == costs[0] - best, "prefix gain mismatch")
        require(row[f"{prefix}_midpoint_regret"] == costs[(n-k)//2] - best, "midpoint mismatch")
        erased = forward > best and row[f"metadata_{prefix}_bits"] >= row["metadata_forward_bits"]
        require(row[f"{prefix}_saving_erased_by_metadata"] == int(erased), "metadata outcome mismatch")
    require(seq[0] == split[0] and seq[-1] == split[-1], "endpoint mismatch")
    require(k > 2 or seq[0] == forward, "prefix must reproduce forward cost")
    require(all(a <= b for a, b in zip(seq, split)), "split beats sequential at fixed anchor")
    require(row["split_gap"] == row["split"] - row["sequential"], "split gap mismatch")
    require(row["max_fixed_anchor_split_gap"] == max(b-a for a, b in zip(seq, split)),
            "fixed-anchor gap mismatch")
    require(k <= row["split_span"] <= row["split_work"] == row["split"], "invalid split span")
    require(row["split_parallelism"] == row["split_work"] / row["split_span"],
            "parallelism mismatch")


def check_witness(row, k):
    data = row["string"].encode("ascii")
    require(row["forward"] == recurrence(data, 0, 0, 2), "forward witness mismatch")
    for a in range(len(data) - k + 1):
        for name in ("seq", "split"):
            expected = recurrence(data, a, a + k, 2, split=(name == "split"))
            require(row[f"{name}_cost_by_anchor"][a] == expected,
                    f"{name} witness mismatch at anchor {a}")


def verify_pair(path, k, n):
    summary = json.loads(path.read_text(encoding="utf-8"))
    raw = path.with_suffix(".jsonl.gz")
    expected = dict(schema_version=1, model_version="ppc-mo-unit-phrase-v1",
                    alphabet=["A", "B"], anchor_length=k, min_match=2, max_match=None,
                    length=n, max_length=SWEEPS[k], strings=2 ** n, raw_file=raw.name)
    for name, value in expected.items():
        require(type(summary[name]) is type(value) and summary[name] == value,
                f"wrong {name}")
    compressed = raw.read_bytes()
    digest = hashlib.sha256(compressed).hexdigest()
    require(digest == summary["raw_sha256"], "raw SHA256 mismatch")

    metrics = summary["metrics"]
    require(set(metrics) == set(METRICS), "missing or unexpected metrics")
    selected = {metrics[m]["max_witness"] for m in METRICS}
    for metric in GAIN_METRICS:
        selected.update(metrics[metric]["first_witness_by_value"].values())
    histograms = {m: Counter() for m in METRICS}
    first = {m: {} for m in METRICS}
    counts = {f"{prefix}_{outcome}": 0 for prefix in ("seq", "split")
              for outcome in ("better", "equal", "worse")}
    # Stream the archive in binary order. Never retain a full length's rows.
    with gzip.open(io.BytesIO(compressed), "rt", encoding="utf-8") as stream:
        for i in range(2 ** n):
            line = stream.readline()
            require(line, f"missing row {i}")
            row = json.loads(line)
            text = format(i, f"0{n}b").translate(ALPHABET)
            require(row["string"] == text, f"expected {text} at row {i}")
            try:
                check_row(row, k, n)
                if text in selected:
                    check_witness(row, k)
            except ValueError as exc:
                raise ValueError(f"{text}: {exc}") from exc
            for m in METRICS:
                value = (str(Fraction(row["split_work"], row["split_span"]))
                         if m == "split_parallelism" else str(row[m]))
                histograms[m][value] += 1
                first[m].setdefault(value, text)
            for prefix in ("seq", "split"):
                gain = row[f"{prefix}_gain"]
                outcome = "better" if gain > 0 else "equal" if gain == 0 else "worse"
                counts[f"{prefix}_{outcome}"] += 1
        require(not stream.readline(), "extra rows")

    require(summary["counts"] == counts and all(type(v) is int for v in summary["counts"].values()),
            "gain counts mismatch")
    for metric, record in metrics.items():
        hist = histograms[metric]
        require(record["histogram"] == dict(hist)
                and all(type(v) is int for v in record["histogram"].values()),
                f"{metric} histogram mismatch")
        require(first[metric] == record["first_witness_by_value"], f"{metric} witnesses mismatch")
        maximum = max(hist, key=Fraction)
        require(str(record["max"]) == maximum and record["max_witness"] == first[metric][maximum],
                f"{metric} maximum mismatch")
    return {"raw_sha256": digest, "independent_witnesses": len(selected)}


def verify_directory(root, *, allow_subset=False):
    started = time.perf_counter()
    rows = profiles = 0
    inputs = {}
    pairs = list(inventory(root, allow_subset))
    for path, k, n in pairs:
        name = str(path.relative_to(root))
        try:
            evidence = verify_pair(path, k, n)
        except (KeyError, TypeError, ValueError, OSError, EOFError) as exc:
            raise ValueError(f"{name}: {exc}") from exc
        inputs[name] = evidence
        profiles += evidence["independent_witnesses"] * (n - k + 1)
        rows += 2 ** n
    sources = (Path(__file__), Path(__file__).with_name("test_anchor_oracle.py"),
               Path(__file__).resolve().parents[1] / "anchor_compression/characterize.py")
    return {
        "scope": "archive subset" if allow_subset else "complete frozen R1 sweeps",
        "verification_source_sha256": {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                                       for p in sources},
        "raw_rows_checked": rows, "independent_anchor_profiles_checked": profiles,
        "elapsed_seconds": time.perf_counter() - started, "inputs": inputs,
        "limitation": "Only extrema and gain/gap witnesses were independently reparsed. "
                      "Historical Git objects were not checked.",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results-root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--allow-subset", action="store_true",
                        help="verify only the published pairs present and label the result as a subset")
    args = parser.parse_args()
    if args.output.exists():
        parser.error("refusing to overwrite verification evidence")
    try:
        result = verify_directory(args.results_root, allow_subset=args.allow_subset)
        with args.output.open("x", encoding="utf-8") as output:
            json.dump(result, output, indent=2, sort_keys=True)
            output.write("\n")
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(f"{result['scope']}: {result['raw_rows_checked']} rows, "
          f"{result['independent_anchor_profiles_checked']} independent anchor profiles")


if __name__ == "__main__":
    main()
