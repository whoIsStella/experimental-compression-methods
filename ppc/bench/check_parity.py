"""Check deterministic PPC1 encoding and cross-decoding at format boundaries."""
from __future__ import annotations

import argparse
import random
import struct
import subprocess
from pathlib import Path


def fixtures():
    for size in (0, 1, 3, 4, 127, 128, 129):
        yield f"literal-{size}", bytes(range(size)), None
    for size in (5, 131, 132, 133, 263):
        yield f"overlap-{size}", b"A" * size, None
    for distance in (65534, 65535, 65536, 65537):
        # A unique four-byte marker sits exactly one candidate distance away.
        yield f"distance-{distance}", b"ABCD" + b"X" * (distance - 4) + b"ABCD", distance
    noise = random.Random(1337).randbytes(200_000)
    yield "multiple-window-rollovers", noise + noise[-65535:], None


def check_boundary(encoded: bytes, distance: int) -> None:
    """Locate the final token independently so two identical bugs cannot pass."""
    if encoded[:12] != struct.pack("<4sQ", b"PPC1", distance + 4):
        raise ValueError(f"wrong header at distance {distance}")
    pos, decoded = 12, 0
    final_token = None
    while pos < len(encoded):
        tag = encoded[pos]
        start = pos
        pos += 1
        if tag & 0x80:
            length = (tag & 0x7f) + 4
            pos += 2
        else:
            length = tag + 1
            pos += length
        if decoded == distance:
            final_token = encoded[start:pos]
        decoded += length
    expected = (struct.pack("<BH", 0x80, distance) if distance <= 65535
                else b"\x03ABCD")
    if pos != len(encoded) or decoded != distance + 4 or final_token != expected:
        raise ValueError(f"wrong terminal token at distance {distance}")


def invoke(cli: Path, mode: str, data: bytes, label: str) -> bytes:
    result = subprocess.run(
        [str(cli), mode, "-", "-"], input=data, capture_output=True, timeout=30
    )
    if result.returncode:
        raise RuntimeError(f"{label} {cli} {mode} failed with {result.returncode} {result.stderr!r}")
    return result.stdout


def compare(cpp: Path, other: Path) -> None:
    if cpp.samefile(other):
        raise ValueError("specify two distinct executables")
    for label, raw, distance in fixtures():
        a = invoke(cpp, "c", raw, label)
        b = invoke(other, "c", raw, label)
        if a != b:
            raise ValueError(f"{label} encoders disagree")
        if distance is not None:
            check_boundary(a, distance)
        for decoder, frame in ((cpp, b), (other, a)):
            if invoke(decoder, "d", frame, label) != raw:
                raise ValueError(f"{label} cross-decoding failed for {decoder}")
        print(f"{label} passed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cpp", type=Path, required=True)
    other = parser.add_mutually_exclusive_group(required=True)
    other.add_argument("--rust", type=Path)
    other.add_argument("--reference", type=Path, help="earlier CLI for compatibility testing")
    args = parser.parse_args()
    compare(args.cpp.resolve(), (args.rust or args.reference).resolve())
