from hashlib import sha256
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from anchor_compression import directional_costs as costs, heldout
from anchor_compression.cache_experiment import measure
from diagnostics import lending


class DirectionalCosts(unittest.TestCase):
    def test_one_more_literal_byte_crosses_the_side_tag_boundary(self):
        for n in (35, 36, 64):
            data = bytes(range(n))
            directional = 7 + 1 + n - 4
            self.assertEqual(costs.endpoint_cost(data, 4, "split"), directional)
            self.assertEqual(costs.endpoint_cost(data, 4, "split", True),
                             directional + int(n >= 36))

    def test_fallback_and_selection(self):
        for data in (bytes(range(32)), bytes(range(8)) * 4, b"ABCD" * 8):
            row = dict(measure(data, window=4), offset=0)
            result = costs.decompose(row)
            self.assertEqual(sum(result["changes"].values()), result["gap"])
            best = result["selectors"]["with_adaptive"]
            self.assertEqual(best["bytes"], min(result["effective"]["directional"],
                                                result["effective"]["adaptive"]))
            if data == bytes(range(32)):
                self.assertEqual(best["mode"], "raw")
                self.assertEqual(set(result["changes"].values()), {0})
            else:
                self.assertLess(best["bytes"], result["raw_bytes"])

    def test_matrix_validation(self):
        data = bytes(range(32))
        sample = dict(length=32, offset=0, sha256=sha256(data).hexdigest())
        plan = dict(windows=[2, 4, 8], min_match=4, anchor_length=4,
                    files=[dict(path="test", fragments=[sample])])
        rows = [dict(measure(data, window=w, label="test"), offset=0) for w in plan["windows"]]
        digest = sha256(heldout._json(plan)).hexdigest()
        report = dict(schema="acr1-evaluation-v1", manifest=plan, manifest_sha256=digest,
                      rows=rows, windows={str(r["window"]): heldout.summarize([r]) for r in rows})
        self.assertEqual(len(costs.analyze(report, digest)["rows"]), 3)
        with self.assertRaisesRegex(ValueError, "manifest"):
            costs.analyze(report, "0" * 64)
        with self.assertRaisesRegex(ValueError, "wrong file, window or sample"):
            costs.analyze(dict(report, rows=rows[::-1]), digest)
        with self.assertRaisesRegex(ValueError, "incomplete"):
            costs.analyze(dict(report, rows=rows[:-1]), digest)


class LendingTests(unittest.TestCase):
    def test_capacity_and_monotonic_eviction(self):
        for w in (2, 4, 8):
            for left in range(61):
                a = left
                for right in range(61-left):
                    hi = left + 4 + right
                    live = lending.retained(0, hi, a, w)
                    self.assertEqual(len(live), min(hi, 4 + 2*w))
                    self.assertTrue(set(range(a, a+4)) <= live)
                    if hi < 64:
                        self.assertTrue(lending.retained(-1, hi, a, w) <= live | {-1})
                        self.assertTrue(lending.retained(0, hi+1, a, w) <= live | {hi})

    def test_lending_can_trade_distant_bytes_for_contiguity(self):
        live = lending.retained(0, 21, 0, 8)
        self.assertNotIn(4, live)
        self.assertEqual(live, set(range(21)) - {4})

    def test_forbid_reloading_evicted_sources_even_with_correct_crc(self):
        data = b"A"*32
        for compact in (False, True):
            frame = lending.encode(data, 2, 0, [(12, -1), (4, 4), (12, -1)], "RL", compact)
            with self.assertRaisesRegex(ValueError, "illegal lending match"):
                lending.decode(frame)
            valid = lending.encode(data, 2, 0, [(12, -1), (4, 12), (12, -1)], "RL", compact)
            self.assertEqual(lending.decode(valid), (data, 8))
            for broken in (valid[:-1], valid + b"x", valid[:-1] + b"B", b"ACR1" + valid[4:]):
                with self.assertRaises(ValueError):
                    lending.decode(broken)

    @unittest.skipUnless(shutil.which("c++"), "C++17 compiler required")
    def test_independent_oracle_and_replay(self):
        src = Path(lending.__file__).with_name("oracle.cc")
        with tempfile.TemporaryDirectory() as tmp:
            binary = Path(tmp) / "oracle"
            subprocess.run(["c++", "-std=c++17", str(src), "-o", str(binary)], check=True)
            for data, w, saved in ((b"abcdefgh" * 4, 4, 0), (b"abcdef" * 6, 4, 2),
                                   (bytes(range(64)), 8, 0)):
                row = dict(measure(data, window=w), offset=0)
                request = f"{data.hex()} {w}\n"
                original = subprocess.check_output([binary], input=request, text=True)
                expected = [cost for key in ("LR", "RL", "anchor", "unrestricted")
                            for cost in row["payload_cost_by_anchor"][key]]
                self.assertEqual(list(map(int, original.split()))[:-10], expected)
                lines = subprocess.check_output([binary, "--lend"], input=request, text=True)
                result = lending.evaluate_row(row, lines.splitlines())
                self.assertEqual(result["full"]["savings"], saved)
                if data == bytes(range(64)):
                    self.assertEqual(result["full"]["adaptive"], row["raw_frame_bytes"])
