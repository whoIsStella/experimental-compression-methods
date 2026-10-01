from __future__ import annotations

import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from verify_cache_results import verify_directory


class CacheVerifierTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.directory = Path(self.temporary.name)
        source = Path(__file__).resolve().parents[1] / "results/resident-cache-v1-2026-09-27"
        for name in ("n04.json", "n04.jsonl.gz"):
            shutil.copyfile(source / name, self.directory / name)

    def edit_summary(self, change):
        path = self.directory / "n04.json"
        summary = json.loads(path.read_text())
        change(summary)
        path.write_text(json.dumps(summary))

    def test_data_only_needs_no_historical_git_objects_and_reports_scope(self):
        with patch("verify_cache_results.subprocess.run", side_effect=AssertionError("Git must not be called")):
            result = verify_directory(self.directory, data_only=True)
        self.assertEqual(result["status"], "data_verified")
        self.assertEqual(result["historical_sources"], "not checked")
        self.assertEqual(result["total_rows"], 16)
        self.assertEqual(result["frames_replayed"], 176)
        self.assertEqual(result["runs"][0]["provenance"]["source_blobs_verified"], 0)

    def test_default_still_requires_recorded_sources(self):
        missing = subprocess.CompletedProcess([], 128, stdout=b"", stderr=b"missing object")
        with patch("verify_cache_results.subprocess.run", return_value=missing):
            with self.assertRaisesRegex(ValueError, "recorded source absent"):
                verify_directory(self.directory)

    def test_data_only_rejects_changed_replay_source_hash(self):
        def change(summary):
            summary["source_sha256"]["ppc/research/anchor_compression/cache_format.py"] = "0" * 64
        self.edit_summary(change)
        with self.assertRaisesRegex(ValueError, "local replay source differs"):
            verify_directory(self.directory, data_only=True)

    def test_data_only_rejects_corrupt_raw_data(self):
        path = self.directory / "n04.jsonl.gz"
        path.write_bytes(path.read_bytes() + b"corruption")
        with self.assertRaisesRegex(ValueError, "raw artifact SHA256 mismatch"):
            verify_directory(self.directory, data_only=True)

    def test_data_only_rejects_incorrect_statistics(self):
        def change(summary):
            summary["modes"]["anchor"]["effective_frame_bytes_sum"] += 1
        self.edit_summary(change)
        with self.assertRaisesRegex(ValueError, "summary mode totals mismatch"):
            verify_directory(self.directory, data_only=True)

    def test_data_only_complete_still_requires_full_domain(self):
        with self.assertRaisesRegex(ValueError, "missing frozen runs"):
            verify_directory(self.directory, complete=True, data_only=True)


if __name__ == "__main__":
    unittest.main()
