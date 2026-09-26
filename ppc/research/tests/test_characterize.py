import itertools
import unittest

from anchor_compression.characterize import measure, metadata_bits, representatives, summarize
from anchor_compression.search import best_sequential_anchor, best_split_anchor, exact_forward_parse


class CharacterizationTests(unittest.TestCase):
    def test_selection_matches_existing_oracle(self):
        for n in range(2, 8):
            for symbols in itertools.product(b"AB", repeat=n):
                data = bytes(symbols)
                seq, split, _, _ = representatives(data, 2, 2)
                self.assertEqual(seq, best_sequential_anchor(data, anchor_length=2, min_match=2))
                self.assertEqual(split, best_split_anchor(data, anchor_length=2, min_match=2))

    def test_smallest_split_separation(self):
        row = measure(b"ABBABAAB")
        self.assertEqual((row['forward'], row['sequential'], row['split']), (6, 5, 6))
        self.assertEqual(row['seq_depth'], 3)

    def test_two_phrase_gain(self):
        row = measure(b"AABBABAABA")
        self.assertEqual((row['forward'], row['sequential']), (7, 5))

    def test_histograms_preserve_counts_and_lexicographic_witnesses(self):
        rows = [measure(bytes(s)) for s in itertools.product(b"AB", repeat=6)]
        summary = summarize(rows)
        self.assertEqual(summary['strings'], 64)
        self.assertEqual(summary['counts']['seq_better'], 2)
        self.assertEqual(summary['metrics']['seq_gain']['first_witness_by_value']['1'], 'ABBABA')
        for metric in summary['metrics'].values():
            self.assertEqual(sum(metric['histogram'].values()), 64)

    def test_metadata_anchor_only_and_negative_control(self):
        self.assertEqual(metadata_bits((), 2, anchor_length=2), 17)
        self.assertEqual(metadata_bits((), 2, anchor_length=2, split=True), 18)
        row = measure(b"ABBABA")
        # Forward: 4*(1+8) + (1+2*3) = 43 bits.
        # Anchor-Split: 16+3+3 + 2*(1+2*3) = 36 bits.
        self.assertEqual(row['metadata_forward_bits'], 43)
        self.assertEqual(row['metadata_split_bits'], 36)


class FamilyRegressionTests(unittest.TestCase):
    def test_unary_doubling_formula_every_anchor(self):
        for n in range(2, 21):
            seq, split, _, splits = representatives(b"A" * n, 2, 2)
            expected = 2 + ((n - 1) // 2).bit_length()
            self.assertEqual(seq.phrase_equivalent_count, expected)
            self.assertEqual(split.phrase_equivalent_count, expected)
            self.assertEqual(exact_forward_parse(b"A" * n, min_match=2).phrase_count, expected)
            for a, parse in enumerate(splits):
                left = ((2 + a - 1) // 2).bit_length()
                right = ((n - a - 1) // 2).bit_length()
                self.assertEqual(parse.phrase_equivalent_count, 2 + left + right)

    def test_unary_midpoint_split_regret_and_no_optimal_parallelism(self):
        for q in range(2, 6):
            row = measure(b"A" * (2 ** q))
            self.assertEqual(row['split_midpoint_regret'], q - 1)
            self.assertEqual(row['split_parallelism'], 1.0)
        row = measure(b"AAAA")
        self.assertEqual(row['seq_midpoint_regret'], 1)

    def test_split_can_beat_both_forward_directions(self):
        row = measure(b"ABBABABAAB")
        self.assertEqual((row['forward'], row['sequential'], row['split']), (7, 6, 6))
        self.assertEqual(exact_forward_parse(b"ABBABABAAB"[::-1], min_match=2).phrase_count, 7)

    def test_dominance_requires_anchor_assumption(self):
        row = measure(b"AAAA", k=4, minimum=2)
        self.assertEqual((row['forward'], row['sequential'], row['split']), (3, 4, 4))


    def test_shorter_anchor_can_hurt_split_but_not_sequential(self):
        small = measure(b"ABBABABAAB", k=1)
        large = measure(b"ABBABABAAB", k=2)
        self.assertEqual(small['sequential'], large['sequential'])
        self.assertEqual((small['split'], large['split']), (7, 6))

    def test_observed_two_frontier_family(self):
        # Finite regression domain, not a proof of the family conjecture.
        for r, costs in ((1, (6, 5, 6)), (2, (7, 6, 6)),
                         (3, (7, 6, 7)), (4, (8, 7, 7)), (8, (9, 8, 8))):
            row = measure(b"ABB" + b"AB" * r + b"AAB")
            self.assertEqual((row['forward'], row['sequential'], row['split']), costs)

    def test_metadata_can_erase_a_strict_phrase_saving(self):
        row = measure(b"AAAAABBBABABA")
        self.assertEqual((row['forward'], row['sequential']), (10, 9))
        self.assertEqual((row['metadata_forward_bits'], row['metadata_seq_bits']), (90, 90))
        self.assertEqual(row['seq_saving_erased_by_metadata'], 1)

    def test_sequential_anchor_length_invariance_min_match_three(self):
        for n in range(3, 9):
            for symbols in itertools.product(b"AB", repeat=n):
                costs = [best_sequential_anchor(bytes(symbols), anchor_length=k,
                                                min_match=3).phrase_equivalent_count
                         for k in (1, 2, 3)]
                self.assertEqual(len(set(costs)), 1)

    def test_three_phrase_savings_and_two_phrase_split_penalty(self):
        for text, expected in ((b"ABAAAABBABAAB", (9, 6, 7)),
                               (b"ABBAAAABBAABAB", (9, 6, 6)),
                               (b"AABBABAABAAAB", (8, 6, 8))):
            row = measure(text)
            self.assertEqual((row['forward'], row['sequential'], row['split']), expected)

    def test_maximum_anchor_occurrence_can_exclude_every_optimum(self):
        for text, mode, profile_key in (("AAABAABA", "sequential", "seq_cost_by_anchor"),
                                        ("ABAAAAB", "split", "split_cost_by_anchor")):
            row = measure(text.encode())
            seeds = [text[a:a+2] for a in range(len(text)-1)]
            counts = [seeds.count(seed) for seed in seeds]
            restricted = min(cost for cost, count in zip(row[profile_key], counts)
                             if count == max(counts))
            self.assertGreater(restricted, row[mode])
