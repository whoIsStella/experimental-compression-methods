#!/usr/bin/env python3

from __future__ import annotations

import argparse
import json
import math
import shutil
import statistics
import subprocess
import time
from pathlib import Path
from typing import Callable


def percentile(values: list[float], p: float) -> float:
    if not values:
        return float("nan")
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    position = (len(ordered) - 1) * p
    low = int(math.floor(position))
    high = int(math.ceil(position))
    if low == high:
        return ordered[low]
    weight = position - low
    return ordered[low] * (1.0 - weight) + ordered[high] * weight


def mib_per_second(size: int, seconds: float) -> float:
    if seconds <= 0:
        return float("inf")
    return (size / (1024 * 1024)) / seconds


def run_checked(command: list[str], *, stdout_path: Path | None = None) -> None:
    if stdout_path is None:
        completed = subprocess.run(
            command,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            text=True,
        )
    else:
        with stdout_path.open("wb") as output:
            completed = subprocess.run(
                command,
                stdout=output,
                stderr=subprocess.PIPE,
            )

    if completed.returncode != 0:
        stderr = completed.stderr
        if isinstance(stderr, bytes):
            stderr = stderr.decode(errors="replace")
        raise RuntimeError(
            f"command failed ({completed.returncode}): {' '.join(command)}\n{stderr}"
        )


def time_operation(
    operation: Callable[[], None],
    *,
    warmups: int,
    trials: int,
) -> list[float]:
    for _ in range(warmups):
        operation()

    timings = []
    for _ in range(trials):
        start = time.perf_counter()
        operation()
        timings.append(time.perf_counter() - start)
    return timings


def summarize_times(times: list[float], input_size: int) -> dict[str, float]:
    p50 = statistics.median(times)
    p95 = percentile(times, 0.95)
    return {
        "p50_s": p50,
        "p95_s": p95,
        "p50_mib_s": mib_per_second(input_size, p50),
        "p95_mib_s": mib_per_second(input_size, p95),
    }


def weissman_style(
    candidate_ratio: float,
    candidate_time: float,
    baseline_ratio: float,
    baseline_time: float,
) -> float | None:
    if (
        candidate_ratio <= 1.0
        or baseline_ratio <= 1.0
        or candidate_time <= 0
        or baseline_time <= 0
    ):
        return None

    candidate = math.log(candidate_ratio) / candidate_time
    baseline = math.log(baseline_ratio) / baseline_time
    if baseline == 0:
        return None
    return candidate / baseline


def measure_baseline(
    name: str,
    source: Path,
    workdir: Path,
    *,
    warmups: int,
    trials: int,
) -> dict | None:
    if name == "gzip":
        executable = shutil.which("gzip")
        if executable is None:
            return None

        compressed = workdir / f"{source.name}.gz"
        decoded = workdir / f"{source.name}.gzip.decoded"

        def encode() -> None:
            run_checked([executable, "-9", "-c", str(source)], stdout_path=compressed)

        def decode() -> None:
            run_checked([executable, "-d", "-c", str(compressed)], stdout_path=decoded)

    elif name == "zstd":
        executable = shutil.which("zstd")
        if executable is None:
            return None

        compressed = workdir / f"{source.name}.zst"
        decoded = workdir / f"{source.name}.zstd.decoded"

        def encode() -> None:
            run_checked(
                [executable, "-19", "-q", "-f", "-o", str(compressed), str(source)]
            )

        def decode() -> None:
            run_checked(
                [executable, "-d", "-q", "-f", "-o", str(decoded), str(compressed)]
            )

    else:
        raise ValueError(f"unknown baseline: {name}")

    encode_times = time_operation(encode, warmups=warmups, trials=trials)
    decode_times = time_operation(decode, warmups=warmups, trials=trials)
    decode()

    if decoded.read_bytes() != source.read_bytes():
        raise RuntimeError(f"{name} round-trip mismatch for {source.name}")

    size_in = source.stat().st_size
    size_out = compressed.stat().st_size

    return {
        "ratio": size_in / size_out if size_out else float("inf"),
        "size_out": size_out,
        "encode": summarize_times(encode_times, size_in),
        "decode": summarize_times(decode_times, size_in),
    }


def measure_candidate(
    source: Path,
    workdir: Path,
    ppc: str,
    *,
    warmups: int,
    trials: int,
    baselines: list[str],
) -> dict:
    compressed = workdir / f"{source.name}.ppc"
    decoded = workdir / f"{source.name}.ppc.decoded"

    def encode() -> None:
        run_checked([ppc, "c", str(source), str(compressed)])

    def decode() -> None:
        run_checked([ppc, "d", str(compressed), str(decoded)])

    encode_times = time_operation(encode, warmups=warmups, trials=trials)
    decode_times = time_operation(decode, warmups=warmups, trials=trials)
    decode()

    original_bytes = source.read_bytes()
    if decoded.read_bytes() != original_bytes:
        raise RuntimeError(
            f"PPC round-trip mismatch for {source.name}; benchmark rejected"
        )

    size_in = len(original_bytes)
    size_out = compressed.stat().st_size
    ratio = size_in / size_out if size_out else float("inf")
    encode_summary = summarize_times(encode_times, size_in)

    baseline_results = {}
    scores = {}
    for baseline_name in baselines:
        result = measure_baseline(
            baseline_name,
            source,
            workdir,
            warmups=warmups,
            trials=trials,
        )
        if result is None:
            continue
        baseline_results[baseline_name] = result
        scores[baseline_name] = weissman_style(
            ratio,
            encode_summary["p50_s"],
            result["ratio"],
            result["encode"]["p50_s"],
        )

    return {
        "file": source.name,
        "size_in": size_in,
        "size_out": size_out,
        "ratio": ratio,
        "round_trip": True,
        "encode": encode_summary,
        "decode": summarize_times(decode_times, size_in),
        "baselines": baseline_results,
        "weissman_style": scores,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--corpus", required=True, type=Path)
    parser.add_argument("--outdir", default=Path("out_bench"), type=Path)
    parser.add_argument("--ppc", default="./build/ppc")
    parser.add_argument("--warmups", type=int, default=1)
    parser.add_argument("--trials", type=int, default=5)
    parser.add_argument("--baselines", default="gzip,zstd")
    args = parser.parse_args()

    if args.trials < 1 or args.warmups < 0:
        raise SystemExit("trials must be >= 1 and warmups must be >= 0")

    files = sorted(path for path in args.corpus.iterdir() if path.is_file())
    if not files:
        raise SystemExit("corpus contains no files")

    args.outdir.mkdir(parents=True, exist_ok=True)
    workdir = args.outdir / "work"
    workdir.mkdir(exist_ok=True)

    baselines = [name.strip() for name in args.baselines.split(",") if name.strip()]
    results = []

    for source in files:
        result = measure_candidate(
            source,
            workdir,
            args.ppc,
            warmups=args.warmups,
            trials=args.trials,
            baselines=baselines,
        )
        results.append(result)
        print(
            f"{source.name}: ratio={result['ratio']:.3f} "
            f"enc={result['encode']['p50_mib_s']:.1f} MiB/s "
            f"dec={result['decode']['p50_mib_s']:.1f} MiB/s"
        )

    metrics_path = args.outdir / "metrics.jsonl"
    with metrics_path.open("w", encoding="utf-8") as handle:
        for result in results:
            handle.write(json.dumps(result, sort_keys=True) + "\n")

    summary = {
        "files": len(results),
        "all_round_trips_valid": all(item["round_trip"] for item in results),
        "mean_ratio": statistics.fmean(item["ratio"] for item in results),
        "mean_encode_mib_s": statistics.fmean(
            item["encode"]["p50_mib_s"] for item in results
        ),
        "mean_decode_mib_s": statistics.fmean(
            item["decode"]["p50_mib_s"] for item in results
        ),
    }
    (args.outdir / "summary.json").write_text(
        json.dumps(summary, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
