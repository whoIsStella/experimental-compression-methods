#!/usr/bin/env python3
"""Time complete CLI operations and verify each output outside the timed interval."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import platform
import shutil
import statistics
import subprocess
import tempfile
import time
from contextlib import nullcontext
from pathlib import Path

BASELINE_OPTIONS = {"gzip": ["-n", "-9"], "zstd": ["-19", "-q"]}


def percentile(values: list[float], p: float) -> float:
    if not values or not 0 <= p <= 1:
        raise ValueError("percentiles require samples and a probability in [0, 1]")
    ordered = sorted(values)
    position = (len(ordered) - 1) * p
    low = math.floor(position)
    high = math.ceil(position)
    weight = position - low
    return ordered[low] * (1.0 - weight) + ordered[high] * weight


def summarize_times(times: list[float], input_size: int) -> dict:
    if not times or any(t <= 0 or not math.isfinite(t) for t in times):
        raise ValueError("expected positive, finite elapsed times")
    # Inverting a latency percentile reverses the tail and changes interpolation.
    rates = [input_size / (1024 * 1024) / t for t in times]
    return {
        "samples_s": times,
        "p50_s": statistics.median(times),
        "p95_s": percentile(times, 0.95),
        "p50_mib_s": statistics.median(rates),
        "p95_mib_s": percentile(rates, 0.95),
    }


def run_checked(command: list[str], *, stdout_path: Path | None = None) -> float:
    start = time.perf_counter()
    with (stdout_path.open("xb") if stdout_path else nullcontext(subprocess.DEVNULL)) as output:
        completed = subprocess.run(command, stdout=output, stderr=subprocess.PIPE)
    elapsed = time.perf_counter() - start
    if completed.returncode != 0:
        stderr = completed.stderr.decode(errors="replace")
        raise RuntimeError(
            f"command failed ({completed.returncode}): {' '.join(command)}\n{stderr}"
        )
    return elapsed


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


def measure_codec(
    name: str,
    executable: str,
    source: Path,
    original: bytes,
    workdir: Path,
    *,
    warmups: int,
    trials: int,
) -> dict:
    """Pair each encode with a decode of exactly that stream, including warmups."""
    if name != "ppc" and name not in BASELINE_OPTIONS:
        raise ValueError(f"unknown codec: {name}")
    if trials < 1 or warmups < 0:
        raise ValueError("trials must be >= 1 and warmups must be >= 0")
    encode_times = []
    decode_times = []
    reference: bytes
    for index in range(warmups + trials):
        # A tool that exits successfully without producing output must fail.
        with tempfile.TemporaryDirectory(dir=workdir) as directory:
            encoded = Path(directory) / "encoded"
            decoded = Path(directory) / "decoded"
            label = f"{name} {source.name} iteration {index + 1}"
            if name == "gzip":
                enc = run_checked([executable, *BASELINE_OPTIONS[name], "-c", "--", str(source)],
                                  stdout_path=encoded)
            elif name == "zstd":
                enc = run_checked([executable, *BASELINE_OPTIONS[name], "-o", str(encoded),
                                   "--", str(source)])
            else:
                enc = run_checked([executable, "c", str(source), str(encoded)])

            if not encoded.is_file() or not encoded.stat().st_size:
                raise RuntimeError(f"{label} missing or empty encoded output")
            if index == 0:
                reference = encoded.read_bytes()
            elif encoded.read_bytes() != reference:
                raise RuntimeError(f"{label} non-deterministic encoded bytes")

            if name == "gzip":
                dec = run_checked([executable, "-d", "-c", "--", str(encoded)],
                                  stdout_path=decoded)
            elif name == "zstd":
                dec = run_checked([executable, "-d", "-q", "-o", str(decoded), str(encoded)])
            else:
                dec = run_checked([executable, "d", str(encoded), str(decoded)])

            if not decoded.is_file() or decoded.read_bytes() != original:
                raise RuntimeError(f"{label} round-trip mismatch")
            if index >= warmups:
                encode_times.append(enc)
                decode_times.append(dec)

    return {
        "size_in": len(original),
        "size_out": len(reference),
        "encoded_sha256": hashlib.sha256(reference).hexdigest(),
        "ratio": len(original) / len(reference),
        "round_trip": True,
        "encode": summarize_times(encode_times, len(original)),
        "decode": summarize_times(decode_times, len(original)),
    }


def measure_candidate(
    source: Path,
    workdir: Path,
    ppc: str,
    *,
    warmups: int,
    trials: int,
    baselines: dict[str, str | None] | list[str],
) -> dict:
    if isinstance(baselines, list):
        baselines = {name: shutil.which(name) for name in baselines}
    original = source.read_bytes()
    result = measure_codec("ppc", ppc, source, original, workdir, warmups=warmups, trials=trials)
    result.update(file=source.name, input_sha256=hashlib.sha256(original).hexdigest(),
                  baselines={}, skipped_baselines={}, weissman_style={})
    for name, executable in baselines.items():
        if name not in BASELINE_OPTIONS:
            raise ValueError(f"unknown baseline: {name}")
        if executable is None:
            result["skipped_baselines"][name] = "executable unavailable"
            continue
        baseline = measure_codec(name, executable, source, original, workdir,
                                 warmups=warmups, trials=trials)
        result["baselines"][name] = baseline
        result["weissman_style"][name] = weissman_style(
            result["ratio"], result["encode"]["p50_s"],
            baseline["ratio"], baseline["encode"]["p50_s"],
        )
    return result


def summarize_corpus(rows: list[dict]) -> dict:
    """Use totals for corpus metrics and retain unweighted per-file means."""
    total_in = sum(row["size_in"] for row in rows)
    total_out = sum(row["size_out"] for row in rows)
    summary = {
        "files": len(rows),
        "all_round_trips_valid": all(row["round_trip"] for row in rows),
        "total_input_bytes": total_in,
        "total_encoded_bytes": total_out,
        "corpus_ratio": total_in / total_out,
        "mean_ratio": statistics.fmean(row["ratio"] for row in rows),
    }
    for operation in ("encode", "decode"):
        times = [row[operation]["samples_s"] for row in rows]
        totals = [sum(trial) for trial in zip(*times, strict=True)]
        summary[f"corpus_{operation}"] = summarize_times(totals, total_in)
        summary[f"mean_{operation}_mib_s"] = statistics.fmean(
            row[operation]["p50_mib_s"] for row in rows
        )
    return summary


def file_hash(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus", required=True, type=Path)
    parser.add_argument("--outdir", default=Path("out_bench"), type=Path)
    parser.add_argument("--ppc", default="./build/ppc")
    parser.add_argument("--warmups", type=int, default=1)
    parser.add_argument("--trials", type=int, default=5)
    parser.add_argument("--baselines", default="gzip,zstd")
    args = parser.parse_args()

    if args.trials < 1 or args.warmups < 0:
        parser.error("trials must be >= 1 and warmups must be >= 0")
    if args.corpus.resolve() == args.outdir.resolve():
        parser.error("use a different directory for benchmark results")
    baselines = list(dict.fromkeys(n.strip() for n in args.baselines.split(",") if n.strip()))
    unknown = set(baselines) - BASELINE_OPTIONS.keys()
    if unknown:
        parser.error(f"unknown baselines: {sorted(unknown)}")
    ppc = shutil.which(args.ppc)
    if ppc is None:
        parser.error(f"PPC executable unavailable: {args.ppc}")
    files = sorted(path for path in args.corpus.iterdir() if path.is_file())
    if not files:
        parser.error("corpus contains no files")
    baseline_tools = {name: shutil.which(name) for name in baselines}
    tools = {"ppc": ppc, **baseline_tools}
    hashes = {name: file_hash(Path(tool)) for name, tool in tools.items() if tool}

    args.outdir.mkdir(parents=True, exist_ok=True)
    results = []
    with tempfile.TemporaryDirectory(dir=args.outdir) as workdir:
        for source in files:
            result = measure_candidate(
                source,
                Path(workdir),
                ppc,
                warmups=args.warmups,
                trials=args.trials,
                baselines=baseline_tools,
            )
            results.append(result)
            print(
                f"{source.name}: ratio={result['ratio']:.3f} "
                f"enc={result['encode']['p50_mib_s']:.1f} MiB/s "
                f"dec={result['decode']['p50_mib_s']:.1f} MiB/s"
            )

        metrics_path = Path(workdir) / "metrics.jsonl"
        with metrics_path.open("w", encoding="utf-8") as handle:
            for result in results:
                handle.write(json.dumps(result, sort_keys=True, allow_nan=False) + "\n")

        summary = summarize_corpus(results)
        summary.update(
            schema_version=2,
            metrics_sha256=file_hash(metrics_path),
            baselines={name: summarize_corpus([row["baselines"][name] for row in results])
                       for name in results[0]["baselines"]},
            skipped_baselines=results[0]["skipped_baselines"],
            configuration=dict(
                warmups=args.warmups, trials=args.trials,
                baseline_options={name: BASELINE_OPTIONS[name] for name in baselines},
                timing="Wall seconds including process startup and file I/O. Verification excluded.",
                corpus_time="Sum of file times at each trial index, excluding warmups.",
                quantiles="Linear interpolation of latency and input MiB/s samples separately.",
            ),
            environment=dict(
                platform=platform.platform(), python=platform.python_version(),
                executable_sha256=hashes, harness_sha256=file_hash(Path(__file__)),
            ),
        )
        summary_path = Path(workdir) / "summary.json"
        summary_path.write_text(json.dumps(summary, indent=2, sort_keys=True,
                                           allow_nan=False) + "\n", encoding="utf-8")
        # Publish only after all checks succeed. The summary binds the metrics by hash.
        metrics_path.replace(args.outdir / metrics_path.name)
        summary_path.replace(args.outdir / summary_path.name)

    print(f"Corpus: {summary['total_input_bytes']} -> {summary['total_encoded_bytes']} bytes, "
          f"ratio={summary['corpus_ratio']:.3f}")
    for name, reason in summary["skipped_baselines"].items():
        print(f"Skipped {name}: {reason}")


if __name__ == "__main__":
    main()
