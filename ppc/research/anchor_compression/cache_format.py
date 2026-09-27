"""ACR1 accounting and independent resident-dictionary replay.

Reference-byte counts exclude the encoded input, output sink, Python objects,
and metadata. No search transitions are imported.
"""
from __future__ import annotations

from dataclasses import dataclass
from zlib import crc32

from .model import Phrase

MAGIC = b"ACR1"
_UINT64_MAX = (1 << 64) - 1
_MODES = ("raw", "anchor", "unrestricted", "forward", "reverse",
          "pinned-forward", "pinned-reverse")


@dataclass(frozen=True)
class CachePlan:
    size: int
    mode: str
    parameter: int
    anchor_start: int
    anchor_length: int
    phrases: tuple[Phrase, ...]


@dataclass(frozen=True)
class ReplayStats:
    mode: str
    peak_reference_bytes: int
    output_bytes: int
    phrase_count: int


def _uint(value: int) -> None:
    if type(value) is not int or not 0 <= value <= _UINT64_MAX:
        raise ValueError("expected an unsigned uint64 integer")


def _put_varint(value: int) -> bytes:
    _uint(value)
    result = bytearray()
    while value >= 128:
        result.append((value & 127) | 128)
        value >>= 7
    result.append(value)
    return bytes(result)


def _get_varint(data: memoryview, pos: int) -> tuple[int, int]:
    value = 0
    for index in range(10):
        if pos >= len(data):
            raise ValueError("truncated varint")
        byte = data[pos]
        pos += 1
        if index == 9 and byte > 1:
            raise ValueError("varint exceeds uint64")
        value |= (byte & 127) << (7 * index)
        if byte < 128:
            if index and byte == 0:
                raise ValueError("noncanonical varint")
            return value, pos
    raise ValueError("varint exceeds uint64")


def _frame(data: bytes, payload: bytes | bytearray) -> bytes:
    return (MAGIC + _put_varint(len(data)) + _put_varint(len(payload))
            + crc32(data).to_bytes(4, "little") + payload)


def encode_raw(data: bytes) -> bytes:
    if not isinstance(data, bytes):
        raise TypeError("data must be bytes")
    return _frame(data, b"\x00" + data)


def encode_plan(data: bytes, plan: CachePlan, *, raw_fallback: bool = False) -> bytes:
    """Serialize a plan, replay it independently, and optionally choose raw on ties."""
    if not isinstance(data, bytes):
        raise TypeError("data must be bytes")
    for number in (plan.size, plan.parameter, plan.anchor_start, plan.anchor_length):
        _uint(number)
    if plan.size != len(data) or plan.mode not in _MODES[1:]:
        raise ValueError("invalid plan size or mode")
    mode = _MODES.index(plan.mode)
    n, a, k, parameter = (plan.size, plan.anchor_start,
                           plan.anchor_length, plan.parameter)
    if mode in (3, 4):
        if k != 0 or a != (0 if mode == 3 else n) or parameter < 1:
            raise ValueError("invalid rolling plan header")
    elif k < 1 or a + k > n:
        raise ValueError("invalid anchor bounds")
    if mode in (5, 6) and a != (0 if mode == 5 else n - k):
        raise ValueError("invalid pinned anchor position")
    payload = bytearray([mode])
    if mode in (1, 2):
        payload.extend(_put_varint(a))
    if mode not in (3, 4):
        payload.extend(_put_varint(k))
    payload.extend(_put_varint(parameter))
    payload.extend(data[a:a + k])
    left, right = a, a + k
    for phrase in plan.phrases:
        for number in (phrase.target_start, phrase.target_end):
            _uint(number)
        if phrase.side not in ("left", "right") or phrase.kind not in ("literal", "match"):
            raise ValueError("invalid phrase side or kind")
        length = phrase.length
        if length < 1:
            raise ValueError("zero-length or inverted phrase")
        if mode in (3, 5) and phrase.side != "right":
            raise ValueError("forward phrase extends the wrong side")
        if mode in (4, 6) and phrase.side != "left":
            raise ValueError("reverse phrase extends the wrong side")
        target = left - length if phrase.side == "left" else right
        if phrase.target_start != target or target < 0 or phrase.target_end > n:
            raise ValueError("phrase is not a bounded frontier extension")
        kind = int(phrase.kind == "match")
        if mode in (1, 2):
            tag = (length << 2) | (kind << 1) | int(phrase.side == "right")
        else:
            tag = (length << 1) | kind
        payload.extend(_put_varint(tag))
        if kind:
            _uint(phrase.source_start)
            _uint(phrase.source_end)
            if phrase.source_end != phrase.source_start + length or phrase.source_end > n:
                raise ValueError("invalid match source extent")
            source = (n - phrase.source_end if mode in (4, 6)
                      else phrase.source_start)
            payload.extend(_put_varint(source))
        else:
            if phrase.source_start is not None or phrase.source_end is not None:
                raise ValueError("literal has source metadata")
            payload.extend(data[phrase.target_start:phrase.target_end])
        if phrase.side == "left":
            left = target
        else:
            right = phrase.target_end
    if left != 0 or right != n:
        raise ValueError("plan does not cover the input")
    encoded = _frame(data, payload)
    decoded, _ = decode_frame(encoded, max_output_size=n)
    if decoded != data:
        raise ValueError("plan does not reconstruct the input")
    if raw_fallback:
        raw = encode_raw(data)
        if len(raw) <= len(encoded):
            return raw
    return encoded


def decode_frame(encoded: bytes, *, max_output_size: int = 1048576) -> tuple[bytes, ReplayStats]:
    """Replay one frame using only resident bytes for every old source read."""
    if not isinstance(encoded, bytes):
        raise TypeError("encoded must be bytes")
    if type(max_output_size) is not int or max_output_size < 0:
        raise ValueError("max_output_size must be nonnegative")
    data = memoryview(encoded)
    if data[:4] != MAGIC:
        raise ValueError("invalid ACR1 magic")
    n, pos = _get_varint(data, 4)
    if n > max_output_size:
        raise ValueError("output exceeds maximum size")
    payload_size, pos = _get_varint(data, pos)
    if pos + 4 + payload_size != len(data):
        raise ValueError("truncated frame or trailing bytes")
    checksum = int.from_bytes(data[pos:pos + 4], "little")
    payload = data[pos + 4:]
    if not payload or payload[0] >= len(_MODES):
        raise ValueError("empty payload or unknown mode")
    mode = payload[0]
    if mode == 0:
        if len(payload) != n + 1:
            raise ValueError("raw size mismatch")
        output = bytes(payload[1:])
        stats = ReplayStats("raw", 0, n, 0)
    else:
        output, stats = _replay(payload, n, mode)
    if crc32(output) != checksum:
        raise ValueError("CRC32 mismatch")
    return output, stats


def _replay(payload: memoryview, n: int, mode: int) -> tuple[bytes, ReplayStats]:
    pos = 1
    if mode in (1, 2):
        a, pos = _get_varint(payload, pos)
    if mode not in (3, 4):
        k, pos = _get_varint(payload, pos)
    else:
        k = 0
    parameter, pos = _get_varint(payload, pos)
    if mode in (3, 5):
        a = 0
    elif mode in (4, 6):
        a = n - k
    if mode in (3, 4):
        if parameter < 1:
            raise ValueError("rolling reference budget must be positive")
    elif k < 1 or a < 0 or a + k > n:
        raise ValueError("invalid anchor bounds")
    if pos + k > len(payload):
        raise ValueError("truncated anchor")
    output = bytearray(n)
    output[a:a + k] = payload[pos:pos + k]
    resident = {a + offset: payload[pos + offset] for offset in range(k)}
    pos += k
    left, right = a, a + k
    peak = len(resident)
    count = 0

    def retained(lo: int, hi: int) -> set[int]:
        if mode == 2:
            return set(range(lo, hi))
        if mode == 3:
            return set(range(max(lo, hi - parameter), hi))
        if mode == 4:
            return set(range(lo, min(hi, lo + parameter)))
        positions = set(range(a, a + k))
        if mode == 5:
            positions.update(range(max(lo, hi - 2 * parameter), hi))
        elif mode == 6:
            positions.update(range(lo, min(hi, lo + 2 * parameter)))
        else:
            positions.update(range(lo, min(hi, lo + parameter)))
            positions.update(range(max(lo, hi - parameter), hi))
        return positions

    while left != 0 or right != n:
        token, pos = _get_varint(payload, pos)
        if mode in (1, 2):
            length, tag = token >> 2, token & 3
            side, match = tag & 1, tag >= 2
        else:
            length, match = token >> 1, bool(token & 1)
            side = int(mode in (3, 5))
        if length < 1:
            raise ValueError("zero-length token")
        start = right if side else left - length
        end = start + length
        if start < 0 or end > n:
            raise ValueError("token exceeds output bounds")
        if match:
            source, pos = _get_varint(payload, pos)
            if mode in (4, 6):
                source = n - source - length
            if length < 4 or source < left or source + length > right:
                raise ValueError("match source is not a nonoverlapping decoded range")
            if any(index not in resident for index in range(source, source + length)):
                raise ValueError("match source contains nonresident bytes")
            for offset in range(length):
                output[start + offset] = resident[source + offset]
        else:
            if pos + length > len(payload):
                raise ValueError("truncated literal")
            for offset in range(length):
                output[start + offset] = payload[pos + offset]
            pos += length
        new_left, new_right = (left, end) if side else (start, right)
        wanted = retained(new_left, new_right)
        if any(left <= index < right and index not in resident for index in wanted):
            raise ValueError("evicted bytes cannot reenter the reference dictionary")
        for index in tuple(resident):
            if index not in wanted:
                del resident[index]
        # Evict before admitting only this phrase's newly written target bytes.
        # Old sink positions are never read to restore reference storage.
        for index in range(start, end):
            if index in wanted:
                resident[index] = output[index]
        peak = max(peak, len(resident))
        left, right = new_left, new_right
        count += 1
    if pos != len(payload):
        raise ValueError("trailing payload after output completion")
    return bytes(output), ReplayStats(_MODES[mode], peak, n, count)
