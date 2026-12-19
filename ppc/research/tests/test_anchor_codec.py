"""Lossless wire-format and hostile-input contracts for the experimental codec."""

import random
import struct
import unittest
import zlib

from anchor_compression.codec import compress, decompress


def unsigned_varint(value):
    """Independent frame fixture helper; not imported from the codec."""
    result = bytearray()
    while value >= 128:
        result.append((value & 127) | 128)
        value >>= 7
    result.append(value)
    return bytes(result)


def frame(decoded, payload, *, decoded_size=None):
    size = len(decoded) if decoded_size is None else decoded_size
    return (
        b"ABC1"
        + unsigned_varint(size)
        + unsigned_varint(size)
        + unsigned_varint(len(payload))
        + struct.pack("<I", zlib.crc32(decoded))
        + payload
    )


class AnchorCodecTests(unittest.TestCase):
    def test_round_trip_binary_tiny_random_and_multiblock(self):
        rng = random.Random(4817)
        samples = [
            b"",
            b"\x00",
            b"\xff\x00",
            b"ABC",
            bytes(range(256)),
            bytes(range(256)) * 3,
            b"ABCD" * 1025,
            rng.randbytes(769),
        ]
        for strategy in ("anchor", "forward", "reverse", "left-first", "right-first"):
            for data in samples:
                with self.subTest(strategy=strategy, size=len(data)):
                    encoded = compress(
                        data, block_size=256, anchor_length=16,
                        max_match=128, strategy=strategy,
                    )
                    self.assertEqual(decompress(encoded), data)

    def test_schedule_controls_use_the_declared_anchor_and_token_order(self):
        data = b"ABCD" * 3
        # Four raw seed bytes, followed by two 4-byte copies. Decode the
        # wire tags independently so a control cannot alias another strategy.
        for strategy, start, sides in [
            ("forward", 0, [1, 1]), ("reverse", 8, [0, 0]),
            ("left-first", 4, [0, 1]), ("right-first", 4, [1, 0]),
        ]:
            with self.subTest(strategy=strategy):
                encoded = compress(data, strategy=strategy, anchor_length=4)
                self.assertEqual(decompress(encoded), data)
                payload = encoded[11:]
                self.assertEqual(payload[:7], bytes([1, start, 4]) + b"ABCD")
                self.assertEqual(list(payload[7::2]), [18 + side for side in sides])

    def test_fixed_orders_include_literal_runs(self):
        data = b"!" + b"ABCD" * 16 + b"?"
        for strategy, first in [("left-first", 0), ("right-first", 1)]:
            encoded = compress(data, strategy=strategy, anchor_length=4)
            self.assertEqual(decompress(encoded), data)
            payload = encoded[11:]
            self.assertEqual(payload[0], 1)
            pos, sides = 7, []
            while pos < len(payload):
                token = payload[pos]
                self.assertLess(token, 128)
                sides.append(token & 1)
                pos += 1 + (1 if token & 2 else token >> 2)
            self.assertEqual(set(sides), {0, 1})
            self.assertEqual(sides, sorted(sides, reverse=bool(first)))

    def test_block_and_anchor_boundaries(self):
        for size in (15, 16, 17, 255, 256, 257, 511, 512, 513):
            data = (b"abcd1234" * 65)[:size]
            with self.subTest(size=size):
                self.assertEqual(
                    decompress(compress(data, block_size=256, anchor_length=16)),
                    data,
                )
        for block_size in (1, 65536):
            data = (b"abcd" * (block_size // 4 + 1))[:block_size]
            with self.subTest(block_size=block_size):
                self.assertEqual(
                    decompress(compress(data, block_size=block_size, anchor_length=1)),
                    data,
                )

    def test_default_configuration_and_determinism(self):
        data = bytes(range(256)) * 81
        first = compress(data)
        self.assertEqual(first, compress(data))
        self.assertEqual(decompress(first), data)
        self.assertLess(len(first), len(data))

    def test_output_and_block_limits(self):
        data = b"ABCDEF" * 100
        encoded = compress(data, block_size=256, anchor_length=16)
        self.assertEqual(
            decompress(encoded, max_output_size=len(data), max_block_size=256),
            data,
        )
        for limits in (
            {"max_output_size": len(data) - 1},
            {"max_output_size": -1},
            {"max_block_size": 255},
            {"max_block_size": -1},
        ):
            with self.subTest(limits=limits), self.assertRaises(ValueError):
                decompress(encoded, **limits)
        self.assertEqual(decompress(compress(b""), max_output_size=0), b"")

    def test_declared_huge_output_is_rejected(self):
        # A header alone must not trigger an allocation proportional to this size.
        encoded = b"ABC1" + unsigned_varint(1 << 50)
        with self.assertRaises(ValueError):
            decompress(encoded, max_output_size=1024)

    def test_truncation_and_trailing_data(self):
        encoded = compress(b"abcde" * 70, block_size=256, anchor_length=16)
        for end in range(len(encoded)):
            with self.subTest(end=end), self.assertRaises(ValueError):
                decompress(encoded[:end])
        for suffix in (b"\x00", b"garbage", encoded):
            with self.subTest(suffix=suffix[:8]), self.assertRaises(ValueError):
                decompress(encoded + suffix)

    def test_independent_raw_and_anchor_frames(self):
        self.assertEqual(decompress(b"ABC1\x00"), b"")
        self.assertEqual(decompress(frame(b"\x00\xffA", b"\x00\x00\xffA")), b"\x00\xffA")
        # Seed at [4, 8), then copy it to each side. Sources are absolute offsets.
        data = b"ABCDABCDABCD"
        payload = b"\x01\x04\x04ABCD\x12\x04\x13\x04"
        self.assertEqual(decompress(frame(data, payload)), data)
        # Copy from the expanded interval, then finish with one literal per side.
        data = b"XABCDABCDABCDABCDY"
        payload = b"\x01\x05\x04ABCD\x12\x05\x23\x01\x04X\x05Y"
        self.assertEqual(decompress(frame(data, payload)), data)

    def test_corrupt_literal_and_checksum_are_rejected(self):
        valid = frame(b"hello", b"\x00hello")
        corrupt_literal = valid[:-1] + b"x"
        corrupt_checksum = bytearray(valid)
        corrupt_checksum[7] ^= 1
        for encoded in (corrupt_literal, bytes(corrupt_checksum)):
            with self.subTest(encoded=encoded), self.assertRaises(ValueError):
                decompress(encoded)

    def test_malformed_headers_and_sizes(self):
        samples = (
            b"XYZ1\x00",  # Unknown format.
            b"ABC2\x00",  # Unknown version.
            b"ABC1\x80\x00",  # Noncanonical integer.
            b"ABC1" + b"\x80" * 11,  # Unterminated / oversized integer.
            b"ABC1" + b"\xff" * 9 + b"\x02",  # Exceeds uint64.
            b"ABC1\x01\x00\x01" + b"\x00" * 5,  # Empty decoded block.
            b"ABC1\x01\x02\x01" + b"\x00" * 5,  # Block exceeds remaining output.
            b"ABC1\x01\x01" + unsigned_varint(1 << 50),  # Huge payload declaration.
            frame(b"a", b""),  # Missing block mode.
            frame(b"a", b"\x00ab"),  # Raw block exceeds declared size.
            frame(b"ab", b"\x00a"),  # Raw block too short.
            frame(b"a", b"\x02a"),  # Unknown block mode.
            frame(b"a", b"\x00a", decoded_size=65537),  # Block bound.
        )
        for encoded in samples:
            with self.subTest(encoded=encoded[:20]), self.assertRaises(ValueError):
                decompress(encoded)

    def test_invalid_anchor_tokens(self):
        samples = (
            frame(b"ABCD" * 3, b"\x01\x0b\x02AB"),  # Seed extends past block.
            frame(b"ABCD" * 3, b"\x01\x00\x00"),  # Empty seed.
            frame(b"ABCD" * 3, b"\x01\x00\x04ABC"),  # Truncated seed.
            frame(b"ABCDABCD", b"\x01\x04\x04ABCD\x12\x00"),  # Unknown source.
            frame(b"ABCDABCD", b"\x01\x04\x04ABCD\x12\x06"),  # Source overruns.
            frame(b"ABCDABCD", b"\x01\x04\x04ABCD\x00"),  # Zero token length.
            frame(b"ABCDABCD", b"\x01\x04\x04ABCD\x17\x04"),  # Destination overrun.
            frame(b"ABCD" * 3, b"\x01\x04\x04ABCD\x10ABC"),  # Short literal.
            frame(b"ABCD" * 3, b"\x01\x04\x04ABCD\x12\x04\x13\x04\x04X"),  # Token after completion.
        )
        for encoded in samples:
            with self.subTest(encoded=encoded), self.assertRaises(ValueError):
                decompress(encoded)

    def test_invalid_encoder_options(self):
        options = (
            {"block_size": 0},
            {"block_size": 65537},
            {"anchor_length": 0},
            {"block_size": 16, "anchor_length": 17},
            {"max_candidates": 0},
            {"max_candidates": 65},
            {"max_match": 3},
            {"max_match": 65537},
            {"strategy": "unknown"},
        )
        for params in options:
            with self.subTest(params=params), self.assertRaises(ValueError):
                compress(b"test", **params)


if __name__ == "__main__":
    unittest.main()
