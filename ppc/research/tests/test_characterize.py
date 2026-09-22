import itertools
import unittest

from middle_out.characterize import measure, metadata_bits, representatives, summarize
from middle_out.search import best_sequential_anchor, best_split_anchor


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
        # MO-Split: 16+3+3 + 2*(1+2*3) = 36 bits.
        self.assertEqual(row['metadata_forward_bits'], 43)
        self.assertEqual(row['metadata_split_bits'], 36)
