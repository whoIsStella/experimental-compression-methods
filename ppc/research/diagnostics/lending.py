"""Test sharing unused frontier capacity on frozen ACR1 short-block samples.

ACL1 and ACY1 are experimental magic values for the full and compact lending
grammars. Raw and directional frames retain their own original magic values.
Changing the decoder's retention rule never changes the meaning of ACR1.
"""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import subprocess
from zlib import crc32

from anchor_compression.cache_format import _get_varint, _put_varint
from anchor_compression.cache_search import DIRECTIONAL
from anchor_compression.directional_costs import analyze
from anchor_compression.heldout import K, WINDOWS, _json
from verify_cache_results import require


def retained(lo, hi, seed, w):
    """Keep the seed. Assign spare capacity to the opposite edge."""
    left, right = seed - lo, hi - seed - K
    take_left = min(left, w + max(0, w - right))
    take_right = min(right, w + max(0, w - left))
    return (set(range(seed, seed + K)) | set(range(lo, lo + take_left))
            | set(range(hi - take_right, hi)))


def decode(frame):
    """Replay reads solely from the resident dictionary. Return output, peak."""
    magic = frame[:4]
    require(magic in (b"ACL1", b"ACY1"), "unknown lending format")
    view = memoryview(frame)
    n, at = _get_varint(view, 4)
    length, at = _get_varint(view, at)
    require(32 <= n <= 64 and at + 4 + length == len(view) and length >= 5, "bad extent")
    crc = int.from_bytes(view[at:at+4], "little")
    body = view[at+4:]
    if magic == b"ACY1":
        require(1 <= body[0] <= 183, "invalid lending code")
        index, seed = divmod(body[0] - 1, 61)
        w, pos = WINDOWS[index], 1
    else:
        require(body[0] == 1 and body[2] == K and body[3] in WINDOWS, "bad header")
        seed, w, pos = body[1], body[3], 4
    require(seed + K <= n and pos + K <= len(body), "invalid seed")
    output = bytearray(n)
    lo, hi = seed, seed + K
    initial = body[pos:pos+K]
    output[lo:hi] = initial
    live = dict(enumerate(initial, seed))
    pos += K
    peak = K
    while lo or hi < n:
        tag, pos = _get_varint(body, pos)
        size, right = tag >> 2, tag & 1
        start = hi if right else lo - size
        require(size and 0 <= start <= n - size, "invalid extension")
        if tag & 2:
            src, pos = _get_varint(body, pos)
            require(size >= K and all(i in live for i in range(src, src + size)),
                    "illegal lending match")
            chunk = bytes(live[i] for i in range(src, src + size))
        else:
            require(pos + size <= len(body), "truncated literal")
            chunk = body[pos:pos+size]
            pos += size
        output[start:start+size] = chunk
        lo, hi = min(lo, start), max(hi, start + size)
        wanted = retained(lo, hi, seed, w)
        for i in live.keys() - wanted:
            del live[i]
        for i, value in enumerate(chunk, start):
            if i in wanted:
                live[i] = value
        require(live.keys() == wanted and len(live) == min(hi - lo, K + 2*w),
                "evicted byte restored or incorrect occupancy")
        peak = max(peak, len(live))
    require(pos == len(body) and crc32(output) == crc, "bad checksum or trailing data")
    return bytes(output), peak


def encode(data, w, seed, steps, schedule, compact):
    """Serialize signed extension lengths and source offsets (-1 for literal)."""
    if compact:
        head = bytes([1 + 61 * WINDOWS.index(w) + seed])
    else:
        head = bytes([1, seed, K, w])
    lo, hi = seed, seed + K
    payload = bytearray(head + data[lo:hi])
    for step, source in steps:
        require(step and source >= -1, "invalid step")
        require(not (schedule == "LR" and lo and step > 0)
                and not (schedule == "RL" and hi < len(data) and step < 0), "wrong order")
        payload.extend(_put_varint((abs(step) << 2) | ((source >= 0) << 1) | (step > 0)))
        start = hi if step > 0 else lo + step
        if source >= 0:
            payload.extend(_put_varint(source))
        else:
            payload.extend(data[start:start+abs(step)])
        lo, hi = min(start, lo), max(hi, start + abs(step))
    require(lo == 0 and hi == len(data), "plan incomplete")
    magic = b"ACY1" if compact else b"ACL1"
    return (magic + _put_varint(len(data)) + _put_varint(len(payload))
            + crc32(data).to_bytes(4, "little") + payload)


def evaluate_row(row, lines):
    data, w = bytes.fromhex(row["data_hex"]), row["window"]
    raw, modes = row["raw_frame_bytes"], row["modes"]
    profiles, frames = {}, {}
    count = len(data) - K + 1
    for name, line in zip(("LR", "RL", "anchor"), lines, strict=True):
        values = list(map(int, line.split()))
        costs = profiles[name] = values[:count]
        seed, size, *tokens = values[count:]
        require(seed == costs.index(min(costs)) and size == len(tokens) and size % 2 == 0,
                "invalid optimum or trace")
        steps = list(zip(tokens[::2], tokens[1::2], strict=True))
        frames[name] = {}
        for compact in (False, True):
            frame = encode(data, w, seed, steps, name, compact)
            output, peak = decode(frame)
            require(output == data and peak <= row["reference_budget"], "failed replay")
            require(len(frame) == 10 + min(costs) - (3 if compact else 0), "price mismatch")
            frames[name]["compact" if compact else "full"] = frame.hex()
    for a, x in enumerate(profiles["anchor"]):
        require(row["payload_cost_by_anchor"]["unrestricted"][a] <= x
                <= min(profiles["LR"][a], profiles["RL"][a]), "schedule hierarchy")
    if w <= K:
        for name, costs in profiles.items():
            require(all(x <= y for x, y in zip(costs, row["payload_cost_by_anchor"][name],
                                               strict=True)), "lost an existing parse")

    def prices(compact):
        key = "compact" if compact else "full"
        d = min(raw, *(modes[m]["forced_frame_bytes"] -
                       ((2 if m.startswith("pinned") else 1) if compact else 0)
                       for m in DIRECTIONAL))
        original = min(raw, modes["anchor"]["forced_frame_bytes"] - (3 if compact else 0))
        f = min(raw, *(len(frames[m][key]) // 2 for m in ("LR", "RL")))
        a = min(raw, len(frames["anchor"][key]) // 2)
        return dict(directional=d, original=original, fixed=f, adaptive=a, gap=a-d,
                    savings=original-a, improved=int(a < original), regressed=int(a > original),
                    wins=int(a < d), ties=int(a == d), losses=int(a > d),
                    selected_fixed=min(d, f), selected_adaptive=min(d, a),
                    marginal=min(d, f) - min(d, a))

    return dict(label=row["label"], offset=row["offset"], size=len(data), window=w,
                payload_cost_by_anchor=profiles, forced_frames=frames,
                full=prices(False), compact=prices(True))


def run(report, digest, oracle):
    analyze(report, digest)
    request = "".join(f"{r['data_hex']} {r['window']}\n" for r in report["rows"])
    lines = subprocess.check_output([oracle, "--lend"], text=True, input=request).splitlines()
    require(len(lines) == 3 * len(report["rows"]), "incomplete solver output")
    results = [evaluate_row(row, lines[3*i:3*i+3]) for i, row in enumerate(report["rows"])]
    windows = {}
    for w in WINDOWS:
        totals = {"full": Counter(), "compact": Counter()}
        for row in results:
            if row["window"] == w:
                for key in totals:
                    totals[key].update(row[key])
        windows[str(w)] = totals
    return dict(schema="lending-v1", manifest_sha256=digest, rows=results, windows=windows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    parser.add_argument("--manifest-sha256", required=True)
    parser.add_argument("--oracle", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    data = args.report.read_bytes()
    result = run(json.loads(data), args.manifest_sha256, args.oracle.resolve())
    result["report_sha256"] = sha256(data).hexdigest()
    with args.output.open("xb") as stream:
        stream.write(_json(result))
    for w, totals in result["windows"].items():
        print(w, "full gap", totals["full"]["gap"], "compact gap", totals["compact"]["gap"])


if __name__ == "__main__":
    main()
