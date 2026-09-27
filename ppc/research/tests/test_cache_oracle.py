"""Independent byte optimum: explicit resident masks and every legal source."""

from dataclasses import replace
from functools import lru_cache
import itertools
import random
import unittest

from anchor_compression.cache_format import CachePlan, decode_frame, encode_plan, encode_raw
from anchor_compression.cache_search import (
    exact_best_anchor,
    exact_parse,
    token_payload_cost,
)
from anchor_compression.model import Phrase


def varint_bytes(value):
    count = 1
    while value >= 128:
        value //= 128
        count += 1
    return count


def resident_mask_optimum(data, *, mode="anchor", anchor_start=0,
                          anchor_length=4, parameter=2, schedule="adaptive"):
    """Search paths while carrying retained positions, independent of production.

    Costs include the forced coded payload header and seed, without raw fallback.
    The resident mask is updated only from its old positions and produced bytes.
    """
    n = len(data)
    directional = mode in ("forward", "reverse", "pinned-forward", "pinned-reverse")
    reverse = mode in ("reverse", "pinned-reverse")
    pinned = mode in ("pinned-forward", "pinned-reverse")
    if mode in ("forward", "reverse"):
        a = b = n if reverse else 0
        header = 1 + varint_bytes(parameter)
    elif pinned:
        a = n - anchor_length if reverse else 0
        b = a + anchor_length
        header = 1 + varint_bytes(anchor_length) + varint_bytes(parameter) + anchor_length
    else:
        a, b = anchor_start, anchor_start + anchor_length
        header = (1 + varint_bytes(a) + varint_bytes(anchor_length)
                  + varint_bytes(parameter) + anchor_length)

    def mask_between(start, stop):
        return sum(1 << index for index in range(start, stop))

    def retained_after(left, right, available):
        retained = 0
        for index in range(left, right):
            if mode == "unrestricted":
                keep = True
            elif mode == "forward":
                keep = right - index <= parameter
            elif mode == "reverse":
                keep = index - left < parameter
            elif pinned:
                active = index - left < 2 * parameter if reverse else right - index <= 2 * parameter
                keep = a <= index < b or active
            else:
                keep = a <= index < b or index - left < parameter or right - index <= parameter
            if keep:
                if not available & (1 << index):
                    raise AssertionError("resident rule rereads an evicted output byte")
                retained |= 1 << index
        return retained

    @lru_cache(None)
    def remaining_cost(left, right, resident):
        if left == 0 and right == n:
            return 0
        best = None
        for side in (0, 1):
            if directional and side != (0 if reverse else 1):
                continue
            if not directional and schedule == "LR" and side == 1 and left:
                continue
            if not directional and schedule == "RL" and side == 0 and right != n:
                continue
            available_length = left if side == 0 else n - right
            for length in range(1, available_length + 1):
                target = left - length if side == 0 else right
                new_left = target if side == 0 else left
                new_right = right if side == 0 else right + length
                produced = mask_between(target, target + length)
                next_resident = retained_after(new_left, new_right, resident | produced)
                tail = remaining_cost(new_left, new_right, next_resident)
                literal_tag = 0 if directional else side
                shift = 1 if directional else 2
                literal = varint_bytes((length << shift) | literal_tag) + length + tail
                best = literal if best is None else min(best, literal)
                if length < 4:
                    continue
                for source in range(n - length + 1):
                    if not all(resident & (1 << (source + offset)) for offset in range(length)):
                        continue
                    if not all(data[source + offset] == data[target + offset]
                               for offset in range(length)):
                        continue
                    source_coordinate = n - source - length if reverse else source
                    match_tag = 1 if directional else side + 2
                    match = (varint_bytes((length << shift) | match_tag)
                             + varint_bytes(source_coordinate) + tail)
                    best = min(best, match)
        if best is None:
            raise AssertionError("nonterminal state has no literal transition")
        return best

    return header + remaining_cost(a, b, mask_between(a, b))


class IndependentCacheOracleTests(unittest.TestCase):
    def assert_independent_score(self, data, *, serialized=False, **options):
        expected = resident_mask_optimum(data, **options)
        plan = exact_parse(data, **options)
        self.assertEqual(token_payload_cost(plan), expected, (data, options))
        if serialized:
            frame = encode_plan(data, plan, raw_fallback=False)
            self.assertEqual(len(frame), 8 + varint_bytes(len(data)) + varint_bytes(expected) + expected)
        return expected

    def test_binary_all_anchors_windows_and_fixed_schedules(self):
        for n in range(4, 9):
            for symbols in itertools.product(b"AB", repeat=n):
                data = bytes(symbols)
                for window in (0, 1, 2):
                    for schedule in ("adaptive", "LR", "RL"):
                        scores = []
                        for anchor in range(n - 3):
                            scores.append(self.assert_independent_score(
                                data, anchor_start=anchor, anchor_length=4,
                                parameter=window, schedule=schedule,
                            ))
                        best = exact_best_anchor(data, anchor_length=4,
                                                 parameter=window, schedule=schedule)
                        self.assertEqual(token_payload_cost(best), min(scores))
                        self.assertEqual(best.anchor_start, scores.index(min(scores)))

    def test_binary_rolling_and_pinned_controls(self):
        for n in range(4, 9):
            for symbols in itertools.product(b"AB", repeat=n):
                data = bytes(symbols)
                for window in (0, 1, 2):
                    for mode in ("forward", "reverse", "pinned-forward", "pinned-reverse"):
                        pinned = mode.startswith("pinned-")
                        self.assert_independent_score(
                            data, mode=mode, anchor_length=4 if pinned else 0,
                            parameter=window if pinned else 4 + 2 * window,
                        )

    def test_longer_matching_paths_and_unrestricted_control(self):
        rng = random.Random(20260926)
        samples = [b"A" * 16, b"ABCD" * 4, b"AAAABBBBAAAABBBB", b"ABBAABBABAABABBA"]
        samples += [bytes(rng.choice(b"AB") for _ in range(12)) for _ in range(8)]
        for data in samples:
            for anchor in (0, (len(data) - 4) // 2, len(data) - 4):
                for window in (0, 2, 4):
                    options = dict(anchor_start=anchor, anchor_length=4, parameter=window)
                    adaptive = self.assert_independent_score(data, serialized=True, **options)
                    unrestricted = self.assert_independent_score(
                        data, mode="unrestricted", serialized=True, **options,
                    )
                    self.assertLessEqual(unrestricted, adaptive)
                    for schedule in ("LR", "RL"):
                        fixed = self.assert_independent_score(data, schedule=schedule, **options)
                        self.assertLessEqual(adaptive, fixed)
            for mode in ("forward", "reverse", "pinned-forward", "pinned-reverse"):
                pinned = mode.startswith("pinned-")
                self.assert_independent_score(data, mode=mode, anchor_length=4 if pinned else 0,
                                              parameter=2 if pinned else 8, serialized=True)

    def test_source_and_header_varint_boundaries(self):
        for source in (127, 128):
            data = b"ABCD" + b"x" * (source - 4) + b"ABCD"
            self.assert_independent_score(data, anchor_start=4, anchor_length=len(data) - 4,
                                          parameter=0, serialized=True)
        for seed_length in (127, 128):
            data = b"x" * seed_length + b"ABCD"
            self.assert_independent_score(data, anchor_length=seed_length,
                                          parameter=128, serialized=True)

    def test_reversed_controls_have_symmetric_costs(self):
        samples = [b"ABCD" * 12, b"AAAABBBBAAAAXXXXBBBB", bytes(range(40))]
        for data in samples:
            for mode in ("forward", "pinned-forward"):
                pinned = mode.startswith("pinned-")
                options = dict(anchor_length=4 if pinned else 0, parameter=2 if pinned else 8)
                forward = exact_parse(data, mode=mode, **options)
                reverse_mode = "pinned-reverse" if pinned else "reverse"
                reverse = exact_parse(data[::-1], mode=reverse_mode, **options)
                self.assertEqual(token_payload_cost(forward), token_payload_cost(reverse))

    def test_separated_suffix_commutes_without_changing_bytes_or_cost(self):
        data = b"ABCD" * 12
        anchor = 20
        phrases = []
        left, right = anchor, anchor + 4
        while left or right < len(data):
            for side in ("left", "right"):
                if side == "left" and left:
                    start, end = left - 4, left
                    left -= 4
                elif side == "right" and right < len(data):
                    start, end = right, right + 4
                    right += 4
                else:
                    continue
                phrases.append(Phrase(side, "match", start, end, anchor, anchor + 4))

        def switches(items):
            return sum(a.side != b.side for a, b in zip(items, items[1:]))

        self.assertEqual(switches(phrases), 9)
        for window in (0, 1, 2, 3):
            plan = CachePlan(len(data), "anchor", window, anchor, 4, tuple(phrases))
            left, right = anchor, anchor + 4
            cut, first = 0, "left"
            if window:
                for index, phrase in enumerate(phrases):
                    if phrase.side == "left":
                        left = phrase.target_start
                    else:
                        right = phrase.target_end
                    if anchor - left > window and right - (anchor + 4) > window:
                        cut, first = index + 1, phrase.side
                        break
                else:
                    self.fail("fixture must reach strict separation")
            suffix = phrases[cut:]
            normalized = (tuple(phrases[:cut])
                          + tuple(p for p in suffix if p.side == first)
                          + tuple(p for p in suffix if p.side != first))
            rearranged = replace(plan, phrases=normalized)
            self.assertLess(switches(normalized), switches(phrases))
            self.assertLessEqual(switches(normalized), 1 if window == 0 else 2 * window + 2)
            self.assertEqual(token_payload_cost(rearranged), token_payload_cost(plan))
            original_frame = encode_plan(data, plan, raw_fallback=False)
            new_frame = encode_plan(data, rearranged, raw_fallback=False)
            self.assertEqual(len(original_frame), len(new_frame))
            self.assertEqual(decode_frame(original_frame)[0], data)
            self.assertEqual(decode_frame(new_frame)[0], data)

        for data in (b"AAAABBBBCCCC" * 3, b"ABCD" * 12):
            scores = [token_payload_cost(exact_parse(
                data, anchor_start=12, anchor_length=4, parameter=0, schedule=schedule,
            )) for schedule in ("adaptive", "LR", "RL")]
            self.assertEqual(scores, [scores[0]] * 3)

    def test_touching_window_still_allows_source_across_anchor_boundary(self):
        # a-L == W is not strict separation: [0,2) touches anchor [2,6).
        data = b"ABCDEFghijABCD"
        plan = CachePlan(len(data), "anchor", 2, 2, 4, (
            Phrase("left", "literal", 0, 2),
            Phrase("right", "literal", 6, 10),
            Phrase("right", "match", 10, 14, 0, 4),
        ))
        self.assertEqual(decode_frame(encode_plan(data, plan, raw_fallback=False))[0], data)

    def test_mirrored_blocks_separate_best_adaptive_from_best_fixed_order(self):
        blocks = [bytes(range(8 * i, 8 * (i + 1))) for i in range(3)]
        data = (blocks[2] + blocks[1] + blocks[0] + bytes((128, 129, 130, 131))
                + blocks[0] + blocks[1] + blocks[2])
        raw = encode_raw(data)
        self.assertEqual(len(raw), 63)
        self.assertEqual(decode_frame(raw)[0], data)
        for schedule, fixed_cost, best_cost in (("adaptive", 41, 41), ("LR", 52, 46), ("RL", 52, 46)):
            independent = self.assert_independent_score(
                data, anchor_start=24, anchor_length=4, parameter=8, schedule=schedule,
            )
            self.assertEqual(independent, fixed_cost)
            best = exact_best_anchor(data, anchor_length=4, parameter=8, schedule=schedule)
            self.assertEqual(token_payload_cost(best), best_cost)
            encoded = encode_plan(data, best, raw_fallback=True)
            self.assertEqual(len(encoded), best_cost + 10)
            decoded, stats = decode_frame(encoded)
            self.assertEqual(decoded, data)
            self.assertLessEqual(stats.peak_reference_bytes, 20)
        for mode in ("forward", "reverse", "pinned-forward", "pinned-reverse"):
            pinned = mode.startswith("pinned-")
            options = dict(mode=mode, anchor_length=4 if pinned else 0, parameter=8 if pinned else 20)
            self.assertEqual(self.assert_independent_score(data, **options), 50)
            encoded = encode_plan(data, exact_parse(data, **options), raw_fallback=True)
            self.assertEqual(len(encoded), 60)
            decoded, stats = decode_frame(encoded)
            self.assertEqual(decoded, data)
            self.assertLessEqual(stats.peak_reference_bytes, 20)

    def test_only_separated_suffix_commutes_when_prefix_uses_frontier_source(self):
        data = b"ABCDGHEFABCDEFABABCDABCD"
        prefix = (
            Phrase("left", "literal", 6, 8),
            Phrase("right", "match", 12, 16, 6, 10),
            Phrase("left", "literal", 4, 6),
        )
        suffix = (
            Phrase("right", "match", 16, 20, 8, 12),
            Phrase("left", "match", 0, 4, 8, 12),
            Phrase("right", "match", 20, 24, 8, 12),
        )
        plan = CachePlan(len(data), "anchor", 2, 8, 4, prefix + suffix)
        normalized = replace(plan, phrases=prefix + (suffix[1], suffix[0], suffix[2]))
        self.assertEqual(token_payload_cost(plan), token_payload_cost(normalized))
        original_frame = encode_plan(data, plan, raw_fallback=False)
        normalized_frame = encode_plan(data, normalized, raw_fallback=False)
        self.assertEqual(len(original_frame), len(normalized_frame))
        self.assertEqual(decode_frame(original_frame)[0], data)
        self.assertEqual(decode_frame(normalized_frame)[0], data)
        all_left_first = replace(plan, phrases=(
            tuple(p for p in plan.phrases if p.side == "left")
            + tuple(p for p in plan.phrases if p.side == "right")
        ))
        with self.assertRaisesRegex(ValueError, "nonresident"):
            encode_plan(data, all_left_first, raw_fallback=False)
