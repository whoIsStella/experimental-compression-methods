"""Experimental bounded-block anchor expansion codec, not a novelty claim.

This greedy byte codec is separate from the exact unit-phrase oracle. A fixed
midpoint seed supplies an initial dictionary; either frontier may expand using
already decoded bytes. A prefix seed provides a same-format forward control.
The reverse control starts at the suffix. Fixed schedules exhaust one side
of the midpoint before the other. All controls use the same token prices.

Wire format: ABC1, uvarint(total decoded size), then independent blocks:
uvarint(decoded size), uvarint(payload size), little-endian CRC32, payload.
Payload tag 0 contains raw bytes. Tag 1 contains uvarint(anchor start),
uvarint(anchor length), raw anchor, then tokens. A token is uvarint(length << 2
| kind): kinds 0/1 are left/right literal runs, 2/3 are left/right matches.
Literals carry bytes; matches carry uvarint(absolute source start in block).
Matches contain at least four bytes. Payloads may not exceed decoded size + 1;
the encoder falls back to a raw payload if compression is not smaller.
CRC32 detects accidental corruption; it does not authenticate the stream.
"""
from __future__ import annotations

from zlib import crc32

MAGIC = b"ABC1"
MAX_BLOCK_SIZE = 65536
STRATEGIES = ("anchor", "forward", "reverse", "left-first", "right-first")


def _put_varint(value: int) -> bytes:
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


def _varint_size(value: int) -> int:
    return max(1, (value.bit_length() + 6) // 7)


def _encode_block(data, anchor_length, max_candidates, max_match, strategy):
    n = len(data)
    anchor_length = min(anchor_length, n)
    if strategy == "forward":
        left = 0
    elif strategy == "reverse":
        left = n - anchor_length
    else:
        left = (n - anchor_length) // 2
    right = left + anchor_length
    payload = bytearray(b"\x01")
    payload.extend(_put_varint(left))
    payload.extend(_put_varint(anchor_length))
    payload.extend(data[left:right])
    index: dict[bytes, list[int]] = {}

    def add_sources(start, stop):
        for position in range(start, stop):
            key = data[position:position + 4]
            bucket = index.get(key)
            if bucket is None:
                bucket = index[key] = []
            bucket.append(position)
            if len(bucket) > max_candidates:
                del bucket[0]

    add_sources(left, right - 3)

    def find_match(side):
        if side == 0:
            if left < 4:
                return None
            candidates = index.get(data[left - 4:left], ())
        else:
            if n - right < 4:
                return None
            candidates = index.get(data[right:right + 4], ())
        best = None
        for source in candidates:
            length = 4
            if side == 0:
                cap = min(left, source + 4 - left, max_match)
                while length < cap and data[left - length - 1] == data[source + 3 - length]:
                    length += 1
                source -= length - 4
            else:
                cap = min(n - right, right - source, max_match)
                while length < cap and data[right + length] == data[source + length]:
                    length += 1
            saving = length - _varint_size(length << 2) - _varint_size(source)
            choice = (saving, length, -source)
            if saving > 0 and (best is None or choice > best):
                best = choice
        return best

    pending_side = None
    pending_start = pending_length = 0

    def flush_literals():
        if pending_length:
            payload.extend(_put_varint((pending_length << 2) | pending_side))
            payload.extend(data[pending_start:pending_start + pending_length])

    while left or right < n:
        if strategy in ("left-first", "right-first"):
            # A fixed order applies to literals as well as matches.
            side = int(left == 0) if strategy == "left-first" else int(right < n)
            match = find_match(side)
        else:
            left_match = find_match(0)
            right_match = find_match(1)
            if left_match is not None and (right_match is None or left_match > right_match):
                side, match = 0, left_match
            elif right_match is not None:
                side, match = 1, right_match
            else:
                side, match = (1 if right < n else 0), None

        if match is not None:
            flush_literals()
            pending_side, pending_length = None, 0
            _, length, negative_source = match
            payload.extend(_put_varint((length << 2) | (side + 2)))
            payload.extend(_put_varint(-negative_source))
        else:
            length = 1
            if pending_side != side:
                flush_literals()
                pending_side, pending_length = side, 0
                pending_start = right if side else left - 1
            elif side == 0:
                pending_start -= 1
            pending_length += 1

        if side == 0:
            old_left = left
            left -= length
            add_sources(left, min(old_left, right - 3))
        else:
            old_right = right
            right += length
            add_sources(max(left, old_right - 3), right - 3)
    flush_literals()
    raw = b"\x00" + data
    return bytes(payload) if len(payload) < len(raw) else raw


def compress(
    data: bytes,
    *,
    block_size: int = 8192,
    anchor_length: int = 32,
    max_candidates: int = 4,
    max_match: int = 1024,
    strategy: str = "anchor",
) -> bytes:
    """Encode independent blocks with bounded matcher state and raw fallback.

    Forward and reverse start at opposite ends. Anchor chooses a side
    greedily at each step. Left-first and right-first keep the same midpoint
    seed and finish one side before starting the other.
    The caller owns the input/output buffers; matcher memory is block-bounded.
    """
    if not isinstance(data, bytes):
        raise TypeError("data must be bytes")
    if not 1 <= block_size <= MAX_BLOCK_SIZE:
        raise ValueError("block_size must be between 1 and 65536")
    if not 1 <= anchor_length <= block_size:
        raise ValueError("anchor_length must be between 1 and block_size")
    if not 1 <= max_candidates <= 64:
        raise ValueError("max_candidates must be between 1 and 64")
    if not 4 <= max_match <= MAX_BLOCK_SIZE:
        raise ValueError("max_match must be between 4 and 65536")
    if strategy not in STRATEGIES:
        raise ValueError(f"strategy must be one of {STRATEGIES}")
    result = bytearray(MAGIC)
    result.extend(_put_varint(len(data)))
    for offset in range(0, len(data), block_size):
        block = data[offset:offset + block_size]
        payload = _encode_block(block, anchor_length, max_candidates, max_match, strategy)
        result.extend(_put_varint(len(block)))
        result.extend(_put_varint(len(payload)))
        result.extend(crc32(block).to_bytes(4, "little"))
        result.extend(payload)
    return bytes(result)


def _decode_block(payload: memoryview, size: int) -> bytearray:
    if not payload:
        raise ValueError("empty block payload")
    if payload[0] == 0:
        if len(payload) != size + 1:
            raise ValueError("raw block size mismatch")
        return bytearray(payload[1:])
    if payload[0] != 1:
        raise ValueError("unknown block mode")
    left, pos = _get_varint(payload, 1)
    anchor_length, pos = _get_varint(payload, pos)
    right = left + anchor_length
    if anchor_length < 1 or right > size:
        raise ValueError("invalid anchor bounds")
    if pos + anchor_length > len(payload):
        raise ValueError("truncated anchor")
    output = bytearray(size)
    output[left:right] = payload[pos:pos + anchor_length]
    pos += anchor_length
    while left or right < size:
        token, pos = _get_varint(payload, pos)
        length, kind = token >> 2, token & 3
        if length == 0:
            raise ValueError("zero-length token")
        side = kind & 1
        target = right if side else left - length
        if target < 0 or target + length > size:
            raise ValueError("token exceeds block bounds")
        if kind < 2:
            if pos + length > len(payload):
                raise ValueError("truncated literal")
            value = payload[pos:pos + length]
            pos += length
        else:
            source, pos = _get_varint(payload, pos)
            if length < 4 or source < left or source + length > right:
                raise ValueError("match source is outside the decoded interval")
            value = output[source:source + length]
        output[target:target + length] = value
        if side:
            right += length
        else:
            left -= length
    if pos != len(payload):
        raise ValueError("trailing block payload")
    return output


def decompress(
    encoded: bytes,
    *,
    max_output_size: int = 256 * 1024 * 1024,
    max_block_size: int = MAX_BLOCK_SIZE,
) -> bytes:
    """Decode strictly, checking limits before allocating decoded block memory."""
    if not isinstance(encoded, bytes):
        raise TypeError("encoded must be bytes")
    if max_output_size < 0 or not 1 <= max_block_size <= MAX_BLOCK_SIZE:
        raise ValueError("invalid decompression limits")
    data = memoryview(encoded)
    if data[:4] != MAGIC:
        raise ValueError("invalid format magic")
    total, pos = _get_varint(data, 4)
    if total > max_output_size:
        raise ValueError("decoded size exceeds max_output_size")
    result = bytearray()
    while len(result) < total:
        size, pos = _get_varint(data, pos)
        payload_size, pos = _get_varint(data, pos)
        if not 1 <= size <= max_block_size or size > total - len(result):
            raise ValueError("invalid decoded block size")
        if payload_size < 1 or payload_size > size + 1:
            raise ValueError("invalid encoded block size")
        if pos + 4 + payload_size > len(data):
            raise ValueError("truncated block")
        checksum = int.from_bytes(data[pos:pos + 4], "little")
        pos += 4
        block = _decode_block(data[pos:pos + payload_size], size)
        pos += payload_size
        if crc32(block) != checksum:
            raise ValueError("block checksum mismatch")
        result.extend(block)
    if pos != len(data):
        raise ValueError("trailing bytes after stream")
    return bytes(result)
