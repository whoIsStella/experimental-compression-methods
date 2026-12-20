"""Decode one compact selector frame without the original block or a window hint."""
import sys

from anchor_compression.cache_format import MAGIC, decode_frame
from anchor_compression.heldout import WINDOWS
from diagnostics.lending import decode as decode_shared
from verify_cache_results import require


def decode(frame):
    require(11 <= len(frame) <= 75 and 32 <= frame[4] <= 64
            and frame[5] == len(frame)-10, "invalid compact frame extent")
    if frame[:4] == b"ACY1":
        return decode_shared(frame)[0]
    require(frame[:4] == b"ACX1", "wrong magic")
    code = frame[10]
    if code == 0:
        return decode_frame(MAGIC + frame[4:], max_output_size=64)[0]
    require(184 <= code < 196, "unsupported compact code")
    wi, mode = divmod(code-184, 4)
    w = WINDOWS[wi]
    fields = bytes((3+mode, 4+2*w)) if mode < 2 else bytes((3+mode, 4, w))
    body = fields + frame[11:]
    expanded = MAGIC + bytes((frame[4], len(body))) + frame[6:10] + body
    data, stats = decode_frame(expanded, max_output_size=64)
    require(stats.peak_reference_bytes <= 4 + 2*w, "reference budget exceeded")
    return data


if __name__ == "__main__":
    try:
        sys.stdout.buffer.write(decode(sys.stdin.buffer.read(76)))
    except ValueError as exc:
        sys.exit(str(exc))
