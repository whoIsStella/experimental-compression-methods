"""Regression checks for subprocess timing, trial integrity and aggregate metrics."""

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

if __package__:
    from . import run as bench
else:
    import run as bench


class MetricTests(unittest.TestCase):
    def test_percentiles_are_computed_on_rates(self):
        report = bench.summarize_times([1, 2, 3, 4, 5], 1024**2)
        self.assertAlmostEqual(report["p95_s"], 4.8)
        self.assertAlmostEqual(report["p95_mib_s"], 0.9)
        self.assertAlmostEqual(bench.summarize_times([1, 2], 1024**2)["p50_mib_s"], 0.75)
        self.assertEqual(bench.summarize_times([1], 0)["p95_mib_s"], 0)

    def test_invalid_timing_cannot_publish_invalid_json(self):
        for values in ([], [0], [float("inf")], [float("nan")], [-1]):
            with self.subTest(values=values), self.assertRaises(ValueError):
                bench.summarize_times(values, 1)

    def test_corpus_metrics_use_totals(self):
        def row(size_in, size_out, times):
            stats = bench.summarize_times(times, size_in)
            return dict(size_in=size_in, size_out=size_out, ratio=size_in/size_out,
                        round_trip=True, encode=stats, decode=stats)

        mib = 1024**2
        result = bench.summarize_corpus([row(mib, mib//16, [1, 4]), row(3*mib, 3*mib, [1, 2])])
        self.assertEqual(result["mean_ratio"], 8.5)
        self.assertAlmostEqual(result["corpus_ratio"], 64 / 49)
        self.assertEqual(result["total_input_bytes"], 4*mib)
        self.assertEqual(result["total_encoded_bytes"], 49*mib//16)
        self.assertEqual(result["corpus_encode"]["samples_s"], [2, 6])
        self.assertAlmostEqual(result["corpus_decode"]["p50_mib_s"], (2 + 4/6)/2)


class TrialTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.source = self.root / "original"
        self.original = b"abc" * 12
        self.source.write_bytes(self.original)

    def run_trials(self, name="ppc", fail_at=None, failure="corrupt"):
        counts = {"encode": 0, "decode": 0}

        def command(args, *, stdout_path=None):
            decode = args[1] in ("d", "-d")
            operation = "decode" if decode else "encode"
            counts[operation] += 1
            current = counts[operation]
            if stdout_path:
                target = stdout_path
            elif "-o" in args:
                target = Path(args[args.index("-o") + 1])
            else:
                target = Path(args[-1])
            self.assertFalse(target.exists())
            payload = self.original if decode else b"deterministic"
            if fail_at == (operation, current):
                if failure == "missing":
                    return 1.0
                payload = b"" if failure == "empty" else b"changed"
            target.write_bytes(payload)
            return float(current)

        with patch.object(bench, "run_checked", side_effect=command):
            result = bench.measure_codec(name, name, self.source, self.original, self.root,
                                         warmups=1, trials=3)
        self.assertEqual(counts, {"encode": 4, "decode": 4})
        self.assertEqual(result["encode"]["samples_s"], [2, 3, 4])
        self.assertEqual(result["decode"]["samples_s"], [2, 3, 4])
        return result

    def test_every_trial_including_warmup_is_checked(self):
        for codec in ("ppc", "gzip", "zstd"):
            with self.subTest(codec=codec):
                self.assertTrue(self.run_trials(codec)["round_trip"])
            for index in (1, 2, 3, 4):
                with self.subTest(codec=codec, iteration=index):
                    with self.assertRaisesRegex(RuntimeError, "round-trip mismatch"):
                        self.run_trials(codec, ("decode", index))
                    with self.assertRaisesRegex(RuntimeError, "non-deterministic"):
                        self.run_trials(codec, ("encode", index))

    def test_unwritten_or_empty_output_cannot_reuse_a_previous_success(self):
        for operation in ("encode", "decode"):
            for failure in ("missing", "empty"):
                with self.subTest(operation=operation, failure=failure), self.assertRaises(RuntimeError):
                    self.run_trials(fail_at=(operation, 2), failure=failure)

    def test_failed_run_cannot_publish_incomplete_scores(self):
        out = self.root / "out"
        args = ["run.py", "--ppc", sys.executable, "--corpus", str(self.root),
                "--outdir", str(out), "--baselines", "", "--warmups", "0", "--trials", "3"]
        outputs = iter([b"stream", self.original, b"stream", b"wrong", b"stream", self.original])

        def codec(command):
            Path(command[-1]).write_bytes(next(outputs))
            return 1.0

        with (
            patch.object(sys, "argv", args),
            patch.object(bench, "run_checked", side_effect=codec),
            self.assertRaisesRegex(RuntimeError, "round-trip mismatch"),
        ):
            bench.main()
        self.assertEqual(list(out.iterdir()), [])

    def test_missing_baseline_and_metrics_identity_are_reported(self):
        corpus = self.root / "files"
        corpus.mkdir()
        (corpus / "empty").write_bytes(b"")
        out = self.root / "out"
        args = ["run.py", "--ppc", sys.executable, "--corpus", str(corpus),
                "--outdir", str(out), "--baselines", "gzip", "--warmups", "0", "--trials", "2"]

        def codec(command):
            Path(command[-1]).write_bytes(b"encoded" if command[1] == "c" else b"")
            return 0.03

        with (
            patch.object(sys, "argv", args),
            patch.object(bench.shutil, "which", side_effect=lambda name: None if name == "gzip" else name),
            patch.object(bench, "run_checked", side_effect=codec),
            patch("builtins.print"),
        ):
            bench.main()
        summary = json.loads((out / "summary.json").read_text())
        self.assertEqual(summary["skipped_baselines"], {"gzip": "executable unavailable"})
        self.assertEqual(summary["baselines"], {})
        self.assertEqual(summary["metrics_sha256"], bench.file_hash(out / "metrics.jsonl"))
        self.assertEqual(summary["configuration"]["trials"], 2)
        self.assertEqual(summary["corpus_ratio"], 0)
        self.assertEqual(summary["total_encoded_bytes"], 7)


if __name__ == "__main__":
    unittest.main()
