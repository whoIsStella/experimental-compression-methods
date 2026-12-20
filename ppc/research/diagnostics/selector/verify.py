"""Replay compact selector TSV frames and check their costs with the prior oracle.

Run with ppc/research on PYTHONPATH. The input file contains one hex block per
line. The frame table uses zero-based input IDs and may be in any row order.
"""
import argparse
import csv
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from anchor_compression.cache_format import MAGIC, decode_frame
from anchor_compression.heldout import WINDOWS
from diagnostics import lending
from verify_cache_results import require

POLICIES = ("directional", "selector", "adaptive", "exhaustive")


def replay(frame, data, w):
    # With these block sizes even a raw frame has single-byte length fields.
    require(11 <= len(frame) <= 11 + len(data), "invalid or oversized frame")
    require(frame[4] == len(data) and frame[5] == len(frame) - 10, "bad extent")
    code = frame[10]
    if frame[:4] == b"ACY1":
        require(1 <= code <= 183 and (code-1)//61 == WINDOWS.index(w), "wrong adaptive code")
        kind = "adaptive"
        decoded, peak = lending.decode(frame)
    else:
        require(frame[:4] == b"ACX1", "unknown magic")
        if code == 0:
            kind, head = "raw", b"\0"
        else:
            index, direction = divmod(code - 184, 4)
            require(index == WINDOWS.index(w), "wrong directional code")
            kind = "directional"
            parameter = [4 + 2*w] if direction < 2 else [4, w]
            head = bytes([3 + direction, *parameter])
        # Expand only the mode and parameters. Preserve the original CRC.
        payload = head + frame[11:]
        expanded = MAGIC + bytes([len(data), len(payload)]) + frame[6:10] + payload
        decoded, stats = decode_frame(expanded, max_output_size=len(data))
        peak = stats.peak_reference_bytes
    require(decoded == data and peak <= 4 + 2*w, "reconstruction or occupancy mismatch")
    require(kind == "raw" or len(frame) < len(data) + 11, "raw must win ties")
    return kind, len(frame)


def read_frames(inputs, stream):
    rows = csv.reader(stream, delimiter="\t")
    require(next(rows, None) == ["id", "window", "policy", "frame"], "bad header")
    frames = {}
    for line, fields in enumerate(rows, 2):
        try:
            index, window, policy, encoded = fields
            i, w = int(index), int(window)
            require(0 <= i < len(inputs) and w in WINDOWS and policy in POLICIES, "unknown key")
            group = frames.setdefault((i, w), {})
            require(policy not in group, "duplicate policy")
            group[policy] = replay(bytes.fromhex(encoded), inputs[i], w)
        except ValueError as exc:
            raise ValueError(f"line {line}: {exc}") from exc
    require(len(frames) == len(inputs) * len(WINDOWS)
            and all(len(group) == len(POLICIES) for group in frames.values()), "missing rows")
    return frames


def exact_sizes(oracle, inputs, keys):
    # Both oracle runs return full payload prices before raw fallback.
    request = "".join(f"{inputs[i].hex()} {w}\n" for i, w in keys)

    def run(*options):
        return subprocess.check_output([oracle, *options], input=request, text=True).splitlines()

    baseline, shared = run(), run("--lend")
    require(len(baseline) == len(keys) and len(shared) == 3 * len(keys), "oracle row count")
    for j, (i, w) in enumerate(keys):
        n = len(inputs[i])
        width = n - 3
        prices = list(map(int, baseline[j].split()))
        require(len(prices) == 4*width + 10, "oracle directional prices")
        forward, reverse, pin_f, pin_r = prices[-10:-6]
        # The compact code saves one rolling, two pinned or three anchor bytes.
        d = min(n + 1, forward - 1, reverse - 1, pin_f - 2, pin_r - 2)
        values = list(map(int, shared[3*j + 2].split()))
        require(len(values) >= width + 2 and len(values) == width + 2 + values[width+1],
                "oracle adaptive prices")
        a = min(n + 1, min(values[:width]) - 3)
        yield (i, w), 10 + d, 10 + a


def verify(inputs, stream, oracle):
    require(inputs and all(32 <= len(data) <= 64 for data in inputs), "input size")
    frames = read_frames(inputs, stream)
    for key, directional, adaptive in exact_sizes(oracle, inputs, frames.keys()):
        g = frames[key]
        dk, d = g["directional"]
        ak, a = g["adaptive"]
        sk, s = g["selector"]
        best = g["adaptive"] if a < d else g["directional"]
        require(dk != "adaptive" and ak != "directional" and (d, a) == (directional, adaptive),
                f"{key} exact mode or cost mismatch")
        require(g["exhaustive"] == best, f"{key} wrong exhaustive choice")
        require(min(d, a) <= s <= d and (sk == "adaptive" if s < d else sk == dk),
                f"{key} invalid selector result")
    return {"blocks": len(inputs), "frames": len(frames)*len(POLICIES),
            "oracle_pairs": len(frames)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inputs", type=Path, required=True)
    parser.add_argument("--oracle", type=Path, help="trusted precompiled diagnostics/oracle.cc")
    args = parser.parse_args()
    inputs = [bytes.fromhex(s) for s in args.inputs.read_text(encoding="ascii").splitlines()]
    with TemporaryDirectory() as tmp:
        if args.oracle is None:
            source = Path(lending.__file__).with_name("oracle.cc")
            oracle = Path(tmp) / "oracle"
            subprocess.run([os.environ.get("CXX", "c++"), "-std=c++17", "-O3", str(source),
                            "-o", str(oracle)], check=True)
        else:
            oracle = args.oracle.resolve()
        print(json.dumps(verify(inputs, sys.stdin, oracle)))


if __name__ == "__main__":
    main()
