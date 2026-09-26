"""Independent cost recurrence: explicit source enumeration, no search helpers."""
from functools import lru_cache
import itertools
import unittest

from anchor_compression.search import exact_forward_parse, exact_sequential_parse, exact_split_parse


def recurrence(data, a, b, minimum, cap=None, split=False):
    n = len(data)

    @lru_cache(None)
    def cost(left, right):
        if (left, right) == (0, n):
            return 0
        choices = []
        for side in (0, 1):
            available = left if side == 0 else n - right
            for length in range(1, available + 1):
                start = left - length if side == 0 else right
                end = start + length
                legal = length == 1  # literal
                if length >= minimum and (cap is None or length <= cap):
                    lo = a if split and side == 1 else left
                    hi = b if split and side == 0 else right
                    legal |= any(
                        all(data[start + j] == data[s + j] for j in range(length))
                        for s in range(lo, hi - length + 1)
                    )
                if legal:
                    choices.append(1 + cost(start if side == 0 else left,
                                            end if side == 1 else right))
        return min(choices)

    return b - a + cost(a, b)


class IndependentOracleTests(unittest.TestCase):
    def test_all_fixed_anchors_against_explicit_source_recurrence(self):
        for k, minimum, cap in ((1, 1, None), (1, 2, None), (2, 2, None),
                                (3, 2, None), (2, 2, 2), (2, 3, 2)):
            for n in range(k, 8):
                for symbols in itertools.product(b"AB", repeat=n):
                    data = bytes(symbols)
                    options = dict(anchor_length=k, min_match=minimum, max_match=cap)
                    for a in range(n - k + 1):
                        with self.subTest(data=data, k=k, m=minimum, cap=cap, a=a):
                            seq = exact_sequential_parse(data, anchor_start=a, **options)
                            split = exact_split_parse(data, anchor_start=a, **options)
                            self.assertEqual(seq.phrase_equivalent_count,
                                             recurrence(data, a, a + k, minimum, cap))
                            self.assertEqual(split.phrase_equivalent_count,
                                             recurrence(data, a, a + k, minimum, cap, True))
                    # Empty anchor at the prefix permits only rightward growth.
                    self.assertEqual(exact_forward_parse(data, min_match=minimum,
                                                         max_match=cap).phrase_count,
                                     recurrence(data, 0, 0, minimum, cap))
