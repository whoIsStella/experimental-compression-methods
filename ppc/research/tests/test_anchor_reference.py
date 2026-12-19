import itertools
import unittest

from anchor_compression.search import (
    best_sequential_anchor,
    best_split_anchor,
    exact_forward_parse,
    exact_sequential_parse,
    exact_split_parse,
    midpoint_anchor_start,
)


class AnchorReferenceTests(unittest.TestCase):
    def test_forward_repetition_uses_match(self):
        result = exact_forward_parse(b"ABCDABCD", min_match=4)
        self.assertLess(result.phrase_count, len(b"ABCDABCD"))
        self.assertGreater(result.match_phrases, 0)

    def test_sequential_anchor_compression_reconstructs(self):
        data = b"ABCDABCDABCD"
        result = exact_sequential_parse(
            data,
            anchor_start=4,
            anchor_length=4,
            min_match=4,
        )
        self.assertEqual(result.anchor_start, 4)
        self.assertEqual(result.anchor_end, 8)
        self.assertGreaterEqual(result.max_reference_depth(), 1)

    def test_split_streams_are_structurally_parallel(self):
        data = b"ABCDABCDABCD"
        result = exact_split_parse(
            data,
            anchor_start=4,
            anchor_length=4,
            min_match=4,
        )
        self.assertLessEqual(
            result.ideal_parallel_phrase_span,
            result.sequential_phrase_span,
        )
        self.assertGreaterEqual(result.structural_parallelism, 1.0)

    def test_best_anchor_never_worse_than_midpoint_under_same_model(self):
        data = b"AAAABAAAABAAAA"
        anchor_length = 3
        midpoint = midpoint_anchor_start(len(data), anchor_length)
        middle = exact_sequential_parse(
            data,
            anchor_start=midpoint,
            anchor_length=anchor_length,
            min_match=2,
        )
        best = best_sequential_anchor(
            data,
            anchor_length=anchor_length,
            min_match=2,
        )
        self.assertLessEqual(
            best.phrase_equivalent_count,
            middle.phrase_equivalent_count,
        )

    def test_best_anchor_dominates_forward_when_anchor_fits_forced_literal_prefix(self):
        # With min_match=anchor_length=2, the forward model cannot emit a
        # match before two literal bytes exist. A prefix anchor can therefore
        # simulate the forward parse at the same structural cost.
        for n in range(2, 9):
            for symbols in itertools.product(b"AB", repeat=n):
                data = bytes(symbols)
                forward = exact_forward_parse(data, min_match=2)
                sequential = best_sequential_anchor(
                    data,
                    anchor_length=2,
                    min_match=2,
                )
                split = best_split_anchor(
                    data,
                    anchor_length=2,
                    min_match=2,
                )
                self.assertLessEqual(
                    sequential.phrase_equivalent_count,
                    forward.phrase_count,
                )
                self.assertLessEqual(
                    split.phrase_equivalent_count,
                    forward.phrase_count,
                )

    def test_smallest_known_binary_strict_improvement_witness(self):
        data = b"ABBABA"
        forward = exact_forward_parse(data, min_match=2)
        sequential = best_sequential_anchor(
            data,
            anchor_length=2,
            min_match=2,
        )
        split = best_split_anchor(
            data,
            anchor_length=2,
            min_match=2,
        )
        self.assertEqual(forward.phrase_count, 5)
        self.assertEqual(sequential.phrase_equivalent_count, 4)
        self.assertEqual(split.phrase_equivalent_count, 4)

    def test_midpoint_can_be_suboptimal(self):
        data = b"AABAAB"
        midpoint = midpoint_anchor_start(len(data), 2)
        middle = exact_sequential_parse(
            data,
            anchor_start=midpoint,
            anchor_length=2,
            min_match=2,
        )
        best = best_sequential_anchor(
            data,
            anchor_length=2,
            min_match=2,
        )
        self.assertEqual(middle.phrase_equivalent_count, 5)
        self.assertEqual(best.phrase_equivalent_count, 4)

    def test_exhaustive_small_binary_strings_validate(self):
        for n in range(2, 7):
            for symbols in itertools.product(b"AB", repeat=n):
                data = bytes(symbols)
                exact_forward_parse(data, min_match=2)
                best_sequential_anchor(
                    data,
                    anchor_length=2,
                    min_match=2,
                )
                best_split_anchor(
                    data,
                    anchor_length=2,
                    min_match=2,
                )


if __name__ == "__main__":
    unittest.main()
