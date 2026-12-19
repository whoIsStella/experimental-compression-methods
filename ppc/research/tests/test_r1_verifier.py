"""Use small copies of published records. Never edit the frozen sweeps."""
import gzip
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from anchor_compression.r1_followup import controls
from verify_r1_results import verify_directory


RESEARCH = Path(__file__).resolve().parents[1]


class R1VerifierTests(unittest.TestCase):
    def setUp(self):
        work = TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.sweep = self.root / "r1-binary-k2-m2"
        self.sweep.mkdir()
        self.summary = self.sweep / "n04.json"
        self.raw = self.sweep / "n04.jsonl.gz"
        for path in (self.raw, self.summary):
            shutil.copyfile(RESEARCH / "results" / self.sweep.name / path.name, path)

    def edit_summary(self, edit):
        summary = json.loads(self.summary.read_text())
        edit(summary)
        self.summary.write_text(json.dumps(summary))

    def edit_rows(self, edit):
        rows = list(map(json.loads, gzip.decompress(self.raw.read_bytes()).splitlines()))
        edit(rows)
        data = "".join(json.dumps(row) + "\n" for row in rows).encode()
        self.raw.write_bytes(gzip.compress(data, mtime=0))
        digest = hashlib.sha256(self.raw.read_bytes()).hexdigest()
        self.edit_summary(lambda report: report.update(raw_sha256=digest))

    def check_subset(self):
        return verify_directory(self.root, allow_subset=True)

    def invoke(self, optimized=False):
        command = [sys.executable]
        if optimized:
            command.append("-O")
        command.extend([str(RESEARCH / "tests/verify_r1_results.py"), "--results-root",
                        str(self.root), "--allow-subset", "--output", "report.json"])
        return subprocess.run(command, cwd=self.root, capture_output=True, text=True,
                              env={**os.environ, "PYTHONPATH": str(RESEARCH)})

    def test_complete_mode_requires_all_sweeps(self):
        with self.assertRaisesRegex(ValueError, "missing sweeps"):
            verify_directory(self.root)

    def test_complete_mode_requires_every_published_length(self):
        for k in (1, 3):
            (self.root / f"r1-binary-k{k}-m2").mkdir()
        first = self.root / "r1-binary-k1-m2"
        for suffix in (".json", ".jsonl.gz"):
            name = "n01" + suffix
            shutil.copyfile(RESEARCH / "results" / first.name / name, first / name)
        with self.assertRaisesRegex(ValueError, "missing lengths"):
            verify_directory(self.root)

    def test_subset_is_labeled_and_verifies_outside_checkout(self):
        result = self.invoke(optimized=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        output = self.root / "report.json"
        report = json.loads(output.read_text())
        self.assertEqual(report["scope"], "archive subset")
        self.assertEqual(report["raw_rows_checked"], 16)
        self.assertGreater(report["independent_anchor_profiles_checked"], 0)
        self.assertNotEqual(self.invoke().returncode, 0)
        self.assertEqual(json.loads(output.read_text()), report)

    def test_wrong_digest_fails_even_under_optimization(self):
        self.edit_summary(lambda report: report.update(raw_sha256="0" * 64))
        for optimized in (False, True):
            with self.subTest(optimized=optimized):
                result = self.invoke(optimized)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("SHA256 mismatch", result.stderr)
                self.assertFalse((self.root / "report.json").exists())
        with self.assertRaisesRegex(ValueError, "SHA256 mismatch"):
            controls(self.sweep)

    def test_rehashed_witness_with_plausible_cost_fails_oracle(self):
        def alter(rows):
            # Change only the suffix anchor cost of AAAA in both models.
            # All minima, gains, histograms and gap measurements remain intact.
            for name in ("seq", "split"):
                rows[0][name + "_cost_by_anchor"][-1] = 4
        self.edit_rows(alter)
        with self.assertRaisesRegex(ValueError, "witness mismatch at anchor 2"):
            self.check_subset()
        with self.assertRaisesRegex(ValueError, "symmetry or profile mismatch"):
            controls(self.sweep)

    def test_rehashed_truncated_profile_cannot_skip_an_anchor(self):
        self.edit_rows(lambda rows: rows[-1]["seq_cost_by_anchor"].pop())
        with self.assertRaisesRegex(ValueError, "wrong profile length"):
            self.check_subset()

    def test_missing_metric_is_rejected(self):
        self.edit_summary(lambda report: report["metrics"].pop("seq_gain"))
        with self.assertRaisesRegex(ValueError, "missing or unexpected metrics"):
            self.check_subset()

    def test_wrong_histogram_is_rejected(self):
        self.edit_summary(lambda r: r["metrics"]["split_gain"].update(histogram={}))
        with self.assertRaisesRegex(ValueError, "histogram mismatch"):
            self.check_subset()

    def test_wrong_count_is_rejected(self):
        self.edit_summary(lambda r: r["counts"].update(split_equal=0))
        with self.assertRaisesRegex(ValueError, "gain counts mismatch"):
            self.check_subset()

    def test_invalid_length_is_rejected_before_enumeration(self):
        self.edit_summary(lambda r: r.update(length=1000))
        with self.assertRaisesRegex(ValueError, "wrong length"):
            self.check_subset()

    def test_noncanonical_file_reference_is_rejected(self):
        self.edit_summary(lambda r: r.update(raw_file="../other.jsonl.gz"))
        with self.assertRaisesRegex(ValueError, "wrong raw_file"):
            self.check_subset()

    def test_subset_still_rejects_incomplete_pairs(self):
        self.summary.unlink()
        with self.assertRaisesRegex(ValueError, "missing summary"):
            self.check_subset()

    def test_rehashed_duplicate_row_is_rejected(self):
        self.edit_rows(lambda rows: rows.append(rows[-1]))
        with self.assertRaisesRegex(ValueError, "extra rows"):
            self.check_subset()
        with self.assertRaisesRegex(ValueError, "wrong binary enumeration"):
            controls(self.sweep)
