"""Small, reproducible byte-codec comparison; not a general compression claim.

Run from the repository root with ``python -m
ppc.research.anchor_compression.benchmark --output /tmp/anchor-benchmark.json``.
Every timed result is validated outside its timed interval. Python allocation
peaks are measured separately and do not capture all native codec allocations.
"""

from __future__ import annotations

import argparse
import ctypes
from dataclasses import dataclass
import gzip
import hashlib
import json
import platform
import random
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
import tracemalloc
import zlib
from pathlib import Path
from typing import Callable

from . import codec as anchor_codec


@dataclass(frozen=True)
class Codec:
    name: str
    encode: Callable[[bytes], bytes]
    decode: Callable[[bytes], bytes]
    implementation: str


def build_ppc1_codec(source_root: Path, workdir: Path) -> tuple[Codec | None, dict]:
    """Bind the unchanged native reference in process, including transfer costs."""
    compiler = shutil.which("g++")
    if compiler is None:
        return None, {"skipped": "ppc1: g++ unavailable"}
    source = source_root / "cpp/core_lz/lz_codec.cc"
    header = source_root / "cpp/core_lz/lz_codec.h"
    if not source.is_file() or not header.is_file():
        return None, {"skipped": "ppc1: source or header unavailable"}
    wrapper = workdir / "wrapper.cc"
    library_path = workdir / "ppc1.so"
    wrapper.write_text(
        '#include "lz_codec.h"\n'
        "#include <cstdlib>\n#include <cstring>\n"
        'extern "C" void* transform(const unsigned char* input, size_t size,\n'
        "                            size_t* output_size, int decode) {\n"
        "  try {\n"
        "    std::vector<unsigned char> output;\n"
        "    if (decode) {\n"
        "      std::string error;\n"
        "      if (!ppc::decode_lz(input, size, &output, &error)) return nullptr;\n"
        "    } else output = ppc::encode_lz(input, size, ppc::Params{});\n"
        "    void* memory = std::malloc(output.empty() ? 1 : output.size());\n"
        "    if (!memory) return nullptr;\n"
        "    if (!output.empty()) std::memcpy(memory, output.data(), output.size());\n"
        "    *output_size = output.size();\n"
        "    return memory;\n"
        "  } catch (...) { return nullptr; }\n"
        "}\n"
        'extern "C" void release(void* memory) { std::free(memory); }\n',
        encoding="utf-8",
    )
    flags = ["-O3", "-std=c++17", "-shared", "-fPIC"]
    completed = subprocess.run(
        [compiler, *flags, "-I", str(header.parent.resolve()), str(source.resolve()),
         str(wrapper), "-o", str(library_path)],
        capture_output=True, text=True,
    )
    if completed.returncode:
        raise RuntimeError(f"PPC1 benchmark binding build failed:\n{completed.stderr}")
    library = ctypes.CDLL(str(library_path))
    library.transform.argtypes = [ctypes.c_char_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t), ctypes.c_int]
    library.transform.restype = ctypes.c_void_p
    library.release.argtypes = [ctypes.c_void_p]
    library.release.restype = None

    def transform(data: bytes, decode: bool) -> bytes:
        output_size = ctypes.c_size_t()
        pointer = library.transform(data, len(data), ctypes.byref(output_size), decode)
        if not pointer:
            raise RuntimeError("PPC1 transform failed")
        try:
            return ctypes.string_at(pointer, output_size.value)
        finally:
            library.release(pointer)

    return Codec(
        "ppc1-native",
        lambda data: transform(data, False),
        lambda data: transform(data, True),
        "unchanged C++ PPC1 reference through ctypes; 64KiB window; -O3",
    ), {
        "compiler": subprocess.check_output([compiler, "--version"], text=True).splitlines()[0],
        "flags": flags,
        "source_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
        "header_sha256": hashlib.sha256(header.read_bytes()).hexdigest(),
        "binding_sha256": hashlib.sha256(wrapper.read_bytes()).hexdigest(),
        "note": "Binding allocates and copies output before Python receives it; native allocations are untraced.",
    }


def build_corpora(size: int, seed: int) -> dict[str, bytes]:
    """Generate fixed synthetic stress classes without downloading a corpus."""
    if size < 1024:
        raise ValueError("corpus size must be at least 1024 bytes")
    rng = random.Random(seed)

    def repeat_to_size(data: bytes) -> bytes:
        return (data * ((size + len(data) - 1) // len(data)))[:size]

    source = b"".join(
        (
            f"def transform_{n}(record):\n"
            f"    value = record.get('field_{n % 17}', {n})\n"
            "    if value is None:\n"
            "        return {'status': 'missing', 'value': 0}\n"
            f"    return {{'status': 'ok', 'value': value * {n % 13 + 1}}}\n\n"
        ).encode()
        for n in range(512)
    )
    records = b"".join(
        json.dumps(
            {
                "id": n,
                "group": n % 23,
                "active": n % 5 != 0,
                "path": f"/api/v1/items/{n % 137}",
                "status": ["queued", "running", "complete"][n % 3],
                "score": (n * 17) % 1009,
            },
            separators=(",", ":"),
        ).encode() + b"\n"
        for n in range(1024)
    )
    repeated = repeat_to_size(b"anchor dictionary compression\x00" + bytes(range(64)))
    random_bytes = rng.randbytes(size)
    # Shared short prefixes with conflicting extensions exercise match lookup
    # and direction decisions. This is an adversarial fixture, not a workload.
    common = b"shared-prefix-0123456789:"
    left_right = b"".join(
        bytes([n % 251]) * (n % 31 + 1)
        + common
        + bytes([(n * 53) % 251])
        + common[::-1]
        + bytes([(n * 97) % 251]) * (32 - n % 31)
        for n in range(1024)
    )
    mixed = b"".join(
        (
            source[i : i + 2048]
            + rng.randbytes(2048)
            + records[i : i + 2048]
            + repeated[i : i + 2048]
        )
        for i in range(0, size, 2048)
    )
    return {
        "source_text": repeat_to_size(source),
        "structured_records": repeat_to_size(records),
        "repetition": repeated,
        "random": random_bytes,
        "adversarial_left_right": repeat_to_size(left_right),
        "mixed": repeat_to_size(mixed),
    }


def available_codecs(*, schedule_controls=False) -> tuple[list[Codec], list[str], dict[str, str]]:
    codecs = [
        Codec(
            "ppc-anchor",
            lambda data: anchor_codec.compress(data, strategy="anchor"),
            anchor_codec.decompress,
            "Python research prototype; default codec parameters",
        ),
        Codec(
            "ppc-forward",
            lambda data: anchor_codec.compress(data, strategy="forward"),
            anchor_codec.decompress,
            "Python research prototype; same format, forward-only ablation",
        ),
        Codec("zlib-1", lambda data: zlib.compress(data, 1), zlib.decompress, "native zlib"),
        Codec("zlib-6", lambda data: zlib.compress(data, 6), zlib.decompress, "native zlib"),
        Codec(
            "gzip-6",
            lambda data: gzip.compress(data, compresslevel=6, mtime=0),
            gzip.decompress,
            "Python wrapper around native zlib",
        ),
    ]
    if schedule_controls:
        for strategy in ("reverse", "left-first", "right-first"):
            codecs.append(Codec(
                f"ppc-{strategy}",
                lambda data, side=strategy: anchor_codec.compress(data, strategy=side),
                anchor_codec.decompress,
                f"ABC1 {strategy} with the same matcher, seed length and framing",
            ))
    skipped = []
    versions = {"zlib": zlib.ZLIB_RUNTIME_VERSION}
    try:
        import zstandard
    except ImportError:
        skipped.append("zstandard: optional Python module unavailable")
    else:
        versions["zstandard"] = zstandard.__version__
        versions["libzstd"] = ".".join(map(str, zstandard.ZSTD_VERSION))
        for level in (1, 3):
            # Include context construction in both native directions. The
            # prototype likewise starts with fresh state for each invocation.
            codecs.append(
                Codec(
                    f"zstd-{level}",
                    lambda data, level=level: zstandard.ZstdCompressor(level=level).compress(data),
                    lambda data: zstandard.ZstdDecompressor().decompress(data),
                    "native libzstd through zstandard Python binding",
                )
            )
    return codecs, skipped, versions


def _timing_summary(samples: list[float], input_size: int) -> dict:
    median = statistics.median(samples)
    return {
        "median_seconds": median,
        "min_seconds": min(samples),
        "max_seconds": max(samples),
        "mib_per_second": input_size / (1024 * 1024) / median,
        "samples_seconds": samples,
    }


def _python_peak(operation: Callable[[], bytes]) -> tuple[bytes, int]:
    tracemalloc.start()
    try:
        result = operation()
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    return result, peak


def measure(codec: Codec, raw: bytes, *, warmups: int, trials: int) -> dict:
    encoded = codec.encode(raw)
    if codec.decode(encoded) != raw:
        raise RuntimeError(f"{codec.name}: initial round trip failed")
    encode_samples = []
    decode_samples = []
    for iteration in range(warmups + trials):
        start = time.perf_counter()
        candidate = codec.encode(raw)
        encode_seconds = time.perf_counter() - start
        if candidate != encoded or codec.decode(candidate) != raw:
            raise RuntimeError(f"{codec.name}: encode is non-deterministic or fails round trip")
        start = time.perf_counter()
        decoded = codec.decode(encoded)
        decode_seconds = time.perf_counter() - start
        if decoded != raw:
            raise RuntimeError(f"{codec.name}: timed decode failed round trip")
        if iteration >= warmups:
            encode_samples.append(encode_seconds)
            decode_samples.append(decode_seconds)
    candidate, encode_peak = _python_peak(lambda: codec.encode(raw))
    if candidate != encoded or codec.decode(candidate) != raw:
        raise RuntimeError(f"{codec.name}: memory-measured encode failed round trip")
    decoded, decode_peak = _python_peak(lambda: codec.decode(encoded))
    if decoded != raw:
        raise RuntimeError(f"{codec.name}: memory-measured decode failed round trip")
    return {
        "codec": codec.name,
        "implementation": codec.implementation,
        "input_bytes": len(raw),
        "encoded_bytes": len(encoded),
        "encoded_fraction": len(encoded) / len(raw),
        "compression_ratio": len(raw) / len(encoded),
        "round_trip": True,
        "encode": _timing_summary(encode_samples, len(raw)),
        "decode": _timing_summary(decode_samples, len(raw)),
        "python_traced_encode_peak_bytes": encode_peak,
        "python_traced_decode_peak_bytes": decode_peak,
    }


def _dominates(a: dict, b: dict) -> bool:
    """Descriptive frontier from measured medians; excludes memory measurements."""
    av = (a["encoded_bytes"], a["encode"]["median_seconds"], a["decode"]["median_seconds"])
    bv = (b["encoded_bytes"], b["encode"]["median_seconds"], b["decode"]["median_seconds"])
    return all(x <= y for x, y in zip(av, bv)) and any(x < y for x, y in zip(av, bv))


def run(
    *, size: int = 65536, seed: int = 20260926, warmups: int = 1, trials: int = 5,
    ppc1_source_root: Path | None = None, schedule_controls: bool = False,
) -> dict:
    if warmups < 0 or trials < 1:
        raise ValueError("warmups must be nonnegative and trials must be positive")
    codecs, skipped, versions = available_codecs(schedule_controls=schedule_controls)
    # Keep the shared library and its scratch directory alive until measurement
    # completes. The reference source itself is never written by this harness.
    with tempfile.TemporaryDirectory(prefix="ppc1-benchmark-") as directory:
        ppc1_metadata = None
        if ppc1_source_root is not None:
            ppc1, ppc1_metadata = build_ppc1_codec(ppc1_source_root, Path(directory))
            if ppc1 is None:
                skipped.append(ppc1_metadata["skipped"])
            else:
                codecs.append(ppc1)
        else:
            skipped.append("ppc1: pass --ppc1-source-root ppc to build the unchanged native reference")
        return _run_codecs(
            codecs, skipped, versions, size=size, seed=seed,
            warmups=warmups, trials=trials, ppc1_metadata=ppc1_metadata,
        )


def _run_codecs(
    codecs: list[Codec], skipped: list[str], versions: dict[str, str], *,
    size: int, seed: int, warmups: int, trials: int, ppc1_metadata: dict | None,
) -> dict:
    corpora = build_corpora(size, seed)
    rows = []
    for corpus, raw in corpora.items():
        corpus_rows = []
        for codec in codecs:
            row = measure(codec, raw, warmups=warmups, trials=trials)
            row["corpus"] = corpus
            corpus_rows.append(row)
        for row in corpus_rows:
            row["dominated_by"] = [
                other["codec"] for other in corpus_rows if _dominates(other, row)
            ]
        rows.extend(corpus_rows)
        print(f"{corpus}: {len(corpus_rows)} codecs passed round-trip gates", file=sys.stderr, flush=True)
    return {
        "schema_version": 1,
        "environment": {
            "python": sys.version,
            "platform": platform.platform(),
            "machine": platform.machine(),
            "versions": versions,
            "ppc1": ppc1_metadata,
        },
        "configuration": {"size": size, "seed": seed, "warmups": warmups, "trials": trials,
                          "schedule_controls": any(c.name == "ppc-reverse" for c in codecs)},
        "encoded_bytes_by_codec": {
            codec.name: sum(row["encoded_bytes"] for row in rows if row["codec"] == codec.name)
            for codec in codecs
        },
        "source_sha256": {
            "codec.py": hashlib.sha256(Path(anchor_codec.__file__).read_bytes()).hexdigest(),
            "benchmark.py": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        },
        "corpus_sha256": {name: hashlib.sha256(raw).hexdigest() for name, raw in corpora.items()},
        "methodology": [
            "Six deterministic synthetic corpus classes; no representative real-world corpus claim.",
            "Actual serialized encoded bytes include all codec framing.",
            "In-process warmed wall-clock timings; median and every sample retained.",
            "Every timed invocation is checked outside its timed interval; memory passes are separate.",
            "Python tracemalloc peaks omit unregistered native allocations and are not comparable total-memory figures across codecs.",
            "Timings compare these implementations, not intrinsic algorithm complexity; Python vs native is a confounder.",
            "Measured Pareto dominance uses bytes, encode median, decode median only; no statistical superiority claim.",
        ],
        "skipped": skipped,
        "all_round_trips_valid": all(row["round_trip"] for row in rows),
        "results": rows,
    }


def markdown_report(report: dict) -> str:
    config = report["configuration"]
    lines = [
        "# Anchor compression prototype benchmark",
        "",
        f"{len(report['corpus_sha256'])} synthetic classes of {config['size']:,} bytes; "
        f"seed {config['seed']}; {config['warmups']} warmup and {config['trials']} timed trials per operation.",
        "All results passed exact byte-for-byte round trips. Throughput uses original input bytes.",
        "",
        "| Corpus | Codec | Encoded bytes | Encode MiB/s | Decode MiB/s | Python peak encode/decode KiB |",
        "|---|---|---:|---:|---:|---:|",
    ]
    for row in report["results"]:
        lines.append(
            f"| {row['corpus']} | {row['codec']} | {row['encoded_bytes']:,} | "
            f"{row['encode']['mib_per_second']:.2f} | {row['decode']['mib_per_second']:.2f} | "
            f"{row['python_traced_encode_peak_bytes'] / 1024:.1f} / "
            f"{row['python_traced_decode_peak_bytes'] / 1024:.1f} |"
        )
    lines.extend(["", "## Total size across all inputs", "",
                  "| Codec | Encoded bytes |", "| --- | ---: |"])
    for codec, count in sorted(report["encoded_bytes_by_codec"].items(), key=lambda item: item[1]):
        lines.append(f"| {codec} | {count:,} |")
    lines.extend(["", "Python peaks omit unregistered native allocations.", ""])
    for note in report["methodology"]:
        lines.append(f"- {note}")
    if report["skipped"]:
        lines.extend(["", "Unavailable comparisons: " + "; ".join(report["skipped"]), ""])
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--size", type=int, default=65536)
    parser.add_argument("--seed", type=int, default=20260926)
    parser.add_argument("--warmups", type=int, default=1)
    parser.add_argument("--trials", type=int, default=5)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--ppc1-source-root", type=Path)
    parser.add_argument("--schedule-controls", action="store_true",
                        help="include suffix and both fixed-order midpoint ABC1 encoders")
    args = parser.parse_args()
    markdown = args.output.with_suffix(".md")
    if args.output == markdown or args.output.exists() or markdown.exists():
        parser.error("choose a new JSON output path with an unused Markdown companion")
    report = run(
        size=args.size, seed=args.seed, warmups=args.warmups, trials=args.trials,
        ppc1_source_root=args.ppc1_source_root, schedule_controls=args.schedule_controls,
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8") as output:
        output.write(json.dumps(report, indent=2, sort_keys=True) + "\n")
    with markdown.open("x", encoding="utf-8") as output:
        output.write(markdown_report(report))


if __name__ == "__main__":
    main()
