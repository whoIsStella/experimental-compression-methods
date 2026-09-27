"""Small independent checks of prefix-cache semantics and JSON preservation."""

import json
from pathlib import Path
import random
import unittest

from baseline import POLICIES, PrefixBlockCache, prepare_requests


class PrefixBlockCacheTests(unittest.TestCase):
    def test_reuses_an_earlier_non_immediate_request(self):
        cache = PrefixBlockCache(4)
        self.assertEqual(cache.observe(list(range(8)))["newly_prefilled_tokens"], 8)
        self.assertEqual(cache.observe(list(range(20, 28)))["cache_hit_tokens"], 0)
        result = cache.observe(list(range(8)) + [40, 41, 42, 43])
        self.assertEqual(result, {"logical_tokens": 12, "cache_hit_tokens": 8,
                                  "newly_prefilled_tokens": 4})

    def test_partial_blocks_are_not_reused(self):
        cache = PrefixBlockCache(4)
        self.assertEqual(cache.observe([1, 2, 3])["cache_hit_tokens"], 0)
        self.assertEqual(cache.observe([1, 2, 3, 4, 5])["cache_hit_tokens"], 0)
        self.assertEqual(cache.observe(list(range(1, 9)))["cache_hit_tokens"], 4)
        self.assertEqual(cache.observe(list(range(1, 9)))["cache_hit_tokens"], 8)
        self.assertEqual(cache.observe([1, 2, 3, 4, 5])["newly_prefilled_tokens"], 1)

    def test_matching_later_block_without_matching_prefix_is_not_a_hit(self):
        cache = PrefixBlockCache(4)
        cache.observe([1, 2, 3, 4, 5, 6, 7, 8])
        result = cache.observe([9, 10, 11, 12, 5, 6, 7, 8])
        self.assertEqual(result["cache_hit_tokens"], 0)

    def test_trie_agrees_with_search_of_all_previous_requests(self):
        rng = random.Random(20260927)
        requests = [[], [1, 2, 3], [1, 2, 3, 4], [8, 7, 6, 5], [1, 2, 3, 4, 5]]
        requests += [[rng.randrange(5) for _ in range(rng.randrange(36))] for _ in range(40)]
        requests += [requests[2] + [6, 7, 8, 9], requests[10], requests[20] + [3, 4, 5]]
        for block_size in (1, 4, 16, 64, 128):
            cache = PrefixBlockCache(block_size)
            previous = []
            for tokens in requests:
                expected = 0
                for old in previous:
                    common = 0
                    for left, right in zip(tokens, old):
                        if left != right:
                            break
                        common += 1
                    expected = max(expected, (common // block_size) * block_size)
                actual = cache.observe(tokens)
                self.assertEqual(actual["cache_hit_tokens"], expected)
                self.assertEqual(actual["logical_tokens"], expected + actual["newly_prefilled_tokens"])
                previous.append(tokens)

    def test_invalid_block_sizes_are_rejected(self):
        for invalid in (0, -1, 1.5, True):
            with self.assertRaises(ValueError):
                PrefixBlockCache(invalid)


class WorkloadTests(unittest.TestCase):
    def test_all_policy_snapshots_preserve_frozen_json_semantics(self):
        workload = json.loads(Path(__file__).with_name("workload.json").read_text())
        prepared = {policy: prepare_requests(workload, policy) for policy in POLICIES}
        for policy, requests in prepared.items():
            for item in requests:
                self.assertEqual(json.loads(item["json_payload"]), workload["events"][:item["event_count"]])
        switch = workload["first_minified_request_in_switch_policy"]
        for index, item in enumerate(prepared["pretty_then_minified"]):
            equivalent_policy = "pretty_history" if index + 1 < switch else "minified_from_start"
            self.assertEqual(item["prompt"], prepared[equivalent_policy][index]["prompt"])
        self.assertEqual({r["representation"] for r in prepared["pretty_history"]}, {"pretty"})
        self.assertEqual({r["representation"] for r in prepared["minified_from_start"]}, {"minified"})


if __name__ == "__main__":
    unittest.main()
