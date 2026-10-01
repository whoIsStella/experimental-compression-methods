"""Independent ACR1 fixtures, reference-residency checks, and hostile frames."""
import dataclasses
import struct
import unittest
import zlib

from anchor_compression.cache_format import CachePlan, decode_frame, encode_plan, encode_raw
from anchor_compression.model import Phrase


def u(value):
    result = bytearray()
    while value >= 128:
        result.append((value & 127) | 128)
        value >>= 7
    result.append(value)
    return bytes(result)


def frame(decoded, payload, *, size=None):
    return (b"ACR1" + u(len(decoded) if size is None else size)
            + u(len(payload)) + struct.pack("<I", zlib.crc32(decoded)) + payload)


def literal(side, start, end):
    return Phrase(side, "literal", start, end)


def match(side, start, end, source):
    return Phrase(side, "match", start, end, source, source + end - start)


class CacheFormatTests(unittest.TestCase):
    def test_handbuilt_all_modes_and_reference_peaks(self):
        fixtures = (
            (b"abcd", b"\x00abcd", "raw", 0, 0),
            (b"abcd" * 3, b"\x01\x04\x04\x00abcd\x12\x04\x13\x04", "anchor", 4, 2),
            (b"abcd" * 4, b"\x02\x04\x04\x00abcd\x12\x04\x23\x00", "unrestricted", 16, 2),
            (b"abcd" * 3, b"\x03\x04\x08abcd\x09\x00\x09\x04", "forward", 4, 3),
            (b"abcd" * 3, b"\x04\x04\x08abcd\x09\x00\x09\x04", "reverse", 4, 3),
            (b"abcd" * 3, b"\x05\x04\x00abcd\x09\x00\x09\x00", "pinned-forward", 4, 2),
            (b"abcd" * 3, b"\x06\x04\x00abcd\x09\x00\x09\x00", "pinned-reverse", 4, 2),
        )
        for data, payload, mode, peak, count in fixtures:
            with self.subTest(mode=mode):
                decoded, stats = decode_frame(frame(data, payload))
                self.assertEqual(decoded, data)
                self.assertEqual(dataclasses.astuple(stats), (mode, peak, len(data), count))

    def test_encoder_matches_handbuilt_anchor_and_reverse_frames(self):
        data = b"abcd" * 3
        anchor = CachePlan(12, "anchor", 0, 4, 4,
                           (match("left", 0, 4, 4), match("right", 8, 12, 4)))
        self.assertEqual(encode_plan(data, anchor),
                         frame(data, b"\x01\x04\x04\x00abcd\x12\x04\x13\x04"))
        reverse = CachePlan(12, "reverse", 4, 12, 0,
                            (literal("left", 8, 12), match("left", 4, 8, 8),
                             match("left", 0, 4, 4)))
        self.assertEqual(encode_plan(data, reverse),
                         frame(data, b"\x04\x04\x08abcd\x09\x00\x09\x04"))

    def test_source_may_cross_touching_intervals(self):
        data = b"ABCDEF" * 2
        # First-W [0,2) touches the seed [2,6); all six source bytes are resident.
        payload = b"\x01\x02\x04\x02CDEF\x08AB\x1b\x00"
        decoded, stats = decode_frame(frame(data, payload))
        self.assertEqual(decoded, data)
        self.assertEqual(stats.peak_reference_bytes, 8)

    def test_match_crossing_evicted_gap_is_rejected(self):
        data = b"A" * 16
        # After extending left, resident positions are {0,1,4,5,6,7}; source 0:8 has a gap.
        payload = b"\x01\x04\x04\x02AAAA\x10AAAA\x23\x00"
        with self.assertRaisesRegex(ValueError, "nonresident"):
            decode_frame(frame(data, payload))

    def test_zero_window_does_not_recover_old_output_bytes(self):
        data = b"A" * 12
        for mode in (1, 5):
            header = b"\x01\x00\x04\x00AAAA" if mode == 1 else b"\x05\x04\x00AAAA"
            tokens = b"\x11AAAA\x13\x04" if mode == 1 else b"\x08AAAA\x09\x04"
            with self.subTest(mode=mode), self.assertRaisesRegex(ValueError, "nonresident"):
                decode_frame(frame(data, header + tokens))

    def test_pinned_active_window_and_rolling_eviction(self):
        data = b"abcd" * 4
        for mode in (5, 6):
            # Seed plus two 4-byte matches: seed remains while the active window moves.
            payload = bytes([mode, 4, 2]) + b"abcd\x09\x00\x09\x04\x09\x00"
            _, stats = decode_frame(frame(data, payload))
            self.assertEqual(stats.peak_reference_bytes, 8)
        # A rolling dictionary has forgotten position zero after the second phrase.
        with self.assertRaisesRegex(ValueError, "nonresident"):
            decode_frame(frame(b"abcd" * 3, b"\x03\x04\x08abcd\x09\x00\x09\x00"))

    def test_source_varint_threshold_in_original_and_reverse_coordinates(self):
        data = b"A" * 136
        for mode in ("anchor", "forward", "reverse", "pinned-forward", "pinned-reverse"):
            encoded = []
            for logical_source in (127, 128):
                if mode == "anchor":
                    plan = CachePlan(136, mode, 0, 0, 132,
                                     (match("right", 132, 136, logical_source),))
                    payload = b"\x01\x00" + u(132) + b"\x00" + b"A" * 132 + b"\x13" + u(logical_source)
                elif mode == "forward":
                    plan = CachePlan(136, mode, 132, 0, 0,
                                     (literal("right", 0, 132), match("right", 132, 136, logical_source)))
                    payload = b"\x03" + u(132) + u(264) + b"A" * 132 + b"\x09" + u(logical_source)
                elif mode == "reverse":
                    plan = CachePlan(136, mode, 132, 136, 0,
                                     (literal("left", 4, 136), match("left", 0, 4, 132 - logical_source)))
                    payload = b"\x04" + u(132) + u(264) + b"A" * 132 + b"\x09" + u(logical_source)
                elif mode == "pinned-forward":
                    plan = CachePlan(136, mode, 0, 0, 132,
                                     (match("right", 132, 136, logical_source),))
                    payload = b"\x05" + u(132) + b"\x00" + b"A" * 132 + b"\x09" + u(logical_source)
                else:
                    plan = CachePlan(136, mode, 0, 4, 132,
                                     (match("left", 0, 4, 132 - logical_source),))
                    payload = b"\x06" + u(132) + b"\x00" + b"A" * 132 + b"\x09" + u(logical_source)
                with self.subTest(mode=mode, source=logical_source):
                    result = encode_plan(data, plan)
                    self.assertEqual(result, frame(data, payload))
                    self.assertEqual(decode_frame(result)[0], data)
                    encoded.append(result)
            self.assertEqual(len(encoded[1]), len(encoded[0]) + 1)

    def test_length_tag_boundaries(self):
        for length in (31, 32):
            data = b"A" * (4 + length)
            plan = CachePlan(len(data), "anchor", 0, 0, 4,
                             (literal("right", 4, len(data)),))
            payload = b"\x01\x00\x04\x00AAAA" + u((length << 2) | 1) + b"A" * length
            self.assertEqual(encode_plan(data, plan), frame(data, payload))
            data = b"A" * (2 * length)
            plan = CachePlan(len(data), "anchor", 0, 0, length,
                             (match("right", length, len(data), 0),))
            payload = b"\x01\x00" + u(length) + b"\x00" + b"A" * length + u((length << 2) | 3) + b"\x00"
            self.assertEqual(encode_plan(data, plan), frame(data, payload))
        for length in (63, 64):
            data = b"A" * length
            plan = CachePlan(length, "forward", 8, 0, 0, (literal("right", 0, length),))
            payload = b"\x03\x08" + u(length << 1) + data
            self.assertEqual(encode_plan(data, plan), frame(data, payload))
            data = b"A" * (2 * length)
            plan = CachePlan(len(data), "forward", length, 0, 0,
                             (literal("right", 0, length), match("right", length, len(data), 0)))
            payload = b"\x03" + u(length) + u(length << 1) + b"A" * length + u((length << 1) | 1) + b"\x00"
            self.assertEqual(encode_plan(data, plan), frame(data, payload))

    def test_raw_fallback_chooses_raw_on_exact_frame_tie(self):
        data = b"abcd" * 2
        # Coded payload: mode+B+literal-token+4 bytes+match-token+source = 9 = raw.
        plan = CachePlan(8, "forward", 4, 0, 0,
                         (literal("right", 0, 4), match("right", 4, 8, 0)))
        forced = encode_plan(data, plan)
        self.assertEqual(len(forced), len(encode_raw(data)))
        self.assertEqual(encode_plan(data, plan, raw_fallback=True), encode_raw(data))
        longer = CachePlan(8, "forward", 4, 0, 0, (literal("right", 0, 8),))
        self.assertEqual(encode_plan(data, longer, raw_fallback=True), encode_raw(data))
        data = b"abcd" * 3
        smaller = dataclasses.replace(plan, size=12, phrases=plan.phrases + (match("right", 8, 12, 4),))
        self.assertEqual(encode_plan(data, smaller, raw_fallback=True), encode_plan(data, smaller))

    def test_empty_input_and_output_limit(self):
        for mode, mode_byte in (("forward", 3), ("reverse", 4)):
            self.assertEqual(encode_plan(b"", CachePlan(0, mode, 1, 0, 0, ())), frame(b"", bytes([mode_byte, 1])))
        self.assertEqual(decode_frame(encode_raw(b""), max_output_size=0)[0], b"")
        with self.assertRaisesRegex(ValueError, "maximum"):
            decode_frame(b"ACR1" + u(1 << 50), max_output_size=100)
        with self.assertRaises(ValueError):
            decode_frame(encode_raw(b""), max_output_size=-1)

    def test_bad_varints_at_envelope_headers_tokens_and_sources(self):
        bad = (b"\x80\x00", b"\x81\x00", b"\xff" * 9 + b"\x02", b"\x80" * 10)
        for value in bad:
            samples = (
                b"ACR1" + value,
                b"ACR1\x08" + value,
                frame(b"A" * 8, b"\x01" + value),
                frame(b"A" * 8, b"\x01\x00" + value),
                frame(b"A" * 8, b"\x01\x00\x04" + value),
                frame(b"A" * 8, b"\x03" + value),
                frame(b"A" * 8, b"\x01\x00\x04\x00AAAA" + value),
                frame(b"A" * 8, b"\x01\x00\x04\x00AAAA\x13" + value),
            )
            for encoded in samples:
                with self.subTest(encoded=encoded), self.assertRaises(ValueError):
                    decode_frame(encoded)

    def test_malformed_tokens_seeds_modes_and_raw_lengths(self):
        samples = (
            frame(b"", b""), frame(b"", b"\x07"), frame(b"A", b"\x00"),
            frame(b"", b"\x00A"), frame(b"A" * 8, b"\x01\x07\x04\x00AAAA"),
            frame(b"A" * 8, b"\x01\x00\x00\x00"),
            frame(b"A" * 8, b"\x01\x00\x04\x00AAA"),
            frame(b"A" * 8, b"\x01\x00\x04\x00AAAA\x01"),
            frame(b"A" * 8, b"\x01\x00\x04\x00AAAA\x0f\x00"),
            frame(b"A" * 8, b"\x01\x00\x04\x00AAAA\x13\x01"),
            frame(b"A" * 8, b"\x01\x00\x04\x00AAAA\x13\x04"),
            frame(b"A" * 8, b"\x01\x00\x04\x00AAAA\x17\x00"),
            frame(b"A" * 8, b"\x01\x00\x04\x00AAAA\x11AAA"),
            frame(b"A" * 8, b"\x01\x00\x04\x00AAAA\x13"),
            frame(b"A" * 8, b"\x04\x04\x08AAAA\x09\x05"),
            frame(b"", b"\x03\x00"), frame(b"A" * 4, b"\x06\x05\x00AAAAA"),
        )
        for encoded in samples:
            with self.subTest(encoded=encoded), self.assertRaises(ValueError):
                decode_frame(encoded)

    def test_truncation_crc_and_trailing_bytes(self):
        valid = frame(b"abcd" * 3, b"\x01\x04\x04\x00abcd\x12\x04\x13\x04")
        for length in range(len(valid)):
            with self.subTest(length=length), self.assertRaises(ValueError):
                decode_frame(valid[:length])
        for invalid in (valid + b"X", b"XYZ1" + valid[4:], valid[:6] + bytes([valid[6] ^ 1]) + valid[7:],
                        frame(b"abcd" * 3, b"\x01\x04\x04\x00abcd\x12\x04\x13\x04X")):
            with self.assertRaises(ValueError):
                decode_frame(invalid)

    def test_encoder_rejects_invalid_plans_even_with_fallback(self):
        data = b"abcd" * 2
        good = CachePlan(8, "anchor", 0, 0, 4, (match("right", 4, 8, 0),))
        variants = (
            {"size": 7}, {"parameter": -1}, {"parameter": 1 << 64}, {"anchor_length": 0},
            {"anchor_start": 5}, {"mode": "raw"}, {"phrases": ()},
            {"phrases": (literal("right", 3, 8),)},
            {"phrases": (Phrase("right", "match", 4, 8, 0, 5),)},
            {"phrases": (Phrase("right", "literal", 4, 8, 0, 4),)},
            {"phrases": (match("left", 4, 8, 0),)},
            {"mode": "forward", "anchor_length": 0, "parameter": 0},
            {"mode": "pinned-reverse"},
        )
        for change in variants:
            with self.subTest(change=change), self.assertRaises(ValueError):
                encode_plan(data, dataclasses.replace(good, **change), raw_fallback=True)
        with self.assertRaisesRegex(ValueError, "CRC32"):
            encode_plan(b"abcdefgh", good)


if __name__ == "__main__":
    unittest.main()
