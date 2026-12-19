"""Offline protocol tests. All server calls and tokenizer operations are synthetic."""
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import random
import tempfile
import unittest
from unittest.mock import patch

import run_state_history as runner
import verify_state_history as replay


class FakeEncoding:
    _mergeable_ranks = {b"x": 0}
    _special_tokens = {}
    _pat_str = "mock"

    def encode_ordinary(self, text):
        return text.encode()


class AuditTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.directory = Path(tmp.name) / "mock"
        for module in (runner, replay):
            self.enterContext(patch.object(module, "load_encoding", return_value=FakeEncoding()))
        self.enterContext(patch.object(runner.importlib.metadata, "version", return_value="0.12.0"))
        self.enterContext(patch.object(runner.subprocess, "check_output", return_value="0" * 40))
        self.enterContext(patch.object(runner.os, "fsync"))
        self.enterContext(redirect_stdout(StringIO()))
        self.api = self.enterContext(patch.object(runner, "api", side_effect=self.server))
        self.attempts = 0
        self.failure = None
        self.cases = json.loads(Path(__file__).with_name("state_history_workload.json").read_bytes())["cases"]
        random.Random(20260927).shuffle(self.cases)

    def server(self, path, request=None):
        if path == "/api/tags":
            return {"models": [{"name": runner.MODEL, "digest": runner.DIGEST}]}
        if path == "/api/version":
            return {"version": "test"}
        self.assertEqual(path, "/api/generate")
        case, arm = divmod(self.attempts, 7)
        self.attempts += 1
        if self.failure is not None:
            if isinstance(self.failure, Exception):
                raise self.failure
            return self.failure.copy()
        policy = (arm + case) % 7
        text = json.dumps(self.cases[case]["expected"])
        if policy == 0 and case == 0:
            text = "malformed"
        if policy == 1 and case in (1, 2):
            text = '{"answer":"UNKNOWN"}'
        return dict(response=text, done=True, prompt_eval_count=50-policy, eval_count=2+policy)

    def test_preflight_hash_failure_precedes_api_and_output(self):
        with patch.object(runner, "WORKLOAD_SHA256", "0" * 64):
            with self.assertRaisesRegex(ValueError, "workload digest"):
                runner.run(self.directory)
        self.api.assert_not_called()
        self.assertFalse(self.directory.exists())

    def test_failed_attempt_is_preserved_without_score_or_retry(self):
        for i, failure in enumerate((TimeoutError("offline"), dict(done=False, response="partial"),
                                     dict(done=True, response="{}", eval_count=1),
                                     dict(done=True, response="{}", prompt_eval_count=30, eval_count=-1))):
            with self.subTest(i=i):
                self.failure = failure
                directory = self.directory / str(i)
                with self.assertRaises((ValueError, TimeoutError)):
                    runner.run(directory)
                self.assertEqual(self.attempts, i+1)
                row = json.loads((directory / "responses.jsonl").read_bytes())
                self.assertIn("failure", row)
                self.assertNotIn("correct", row)
                if isinstance(failure, dict):
                    self.assertEqual(row["response"]["response"], failure["response"])
                self.assertFalse((directory / "summary.json").exists())
                with self.assertRaisesRegex(ValueError, "incomplete"):
                    replay.verify(directory)
                with self.assertRaises(FileExistsError):
                    runner.run(directory)

    def test_exact_grading_rejects_ambiguous_or_incorrect_values(self):
        for raw in ('{"answer":1}', '{"answer":false,"answer":true}', '{"answer":true,"extra":1}',
                    '{"answer":NaN}', '{"answer":1e999}'):
            self.assertFalse(runner.grade(raw, {"answer": True})[1])

    def test_full_replay_and_paired_totals(self):
        runner.run(self.directory)
        report = replay.verify(self.directory)
        self.assertEqual(self.attempts, 168)
        self.assertEqual(report["calls"], 168)
        self.assertEqual(report["policies"]["full"]["correct"], 23)
        self.assertEqual(report["policies"]["recent8"]["unknown"], 2)
        self.assertEqual(report["policies"]["recent8"]["input_plus_output_tokens"], 52 * 24)
        self.assertEqual(report["paired_vs_full"]["recent8"],
                         dict(wins=1, losses=2, ties=21, prompt_tokens_saved=24, output_tokens_saved=-24))

    def test_replay_rejects_changes_even_with_updated_artifact_digest(self):
        runner.run(self.directory)
        responses = self.directory / "responses.jsonl"
        totals = self.directory / "summary.json"
        raw = responses.read_bytes()
        metadata = totals.read_bytes()
        responses.write_bytes(raw + b" ")
        with self.assertRaisesRegex(ValueError, "digest"):
            replay.verify(self.directory)
        for change in ("duplicate", "missing", "grade", "request", "counter", "paired"):
            rows = list(map(json.loads, raw.splitlines()))
            summary = json.loads(metadata)
            if change == "duplicate":
                rows[0] = rows[1]
            elif change == "missing":
                rows.pop()
            elif change == "grade":
                rows[0]["correct"] = True
            elif change == "request":
                rows[1]["request_sha256"] = "0" * 64
            elif change == "counter":
                rows[1]["response"]["eval_count"] += 1
            else:
                summary["paired_vs_full"]["typed_store"]["ties"] += 1
            responses.write_text("".join(json.dumps(row)+"\\n" for row in rows))
            summary["responses_sha256"] = runner.digest(responses.read_bytes())
            totals.write_text(json.dumps(summary))
            with self.subTest(change=change), self.assertRaises(ValueError):
                replay.verify(self.directory)


if __name__ == "__main__":
    unittest.main()
