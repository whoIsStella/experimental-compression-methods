import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from anchor_compression import heldout


class HeldOutTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        self.root = base / "samples"
        self.manifest = base / "manifest.json"
        self.output = base / "results.json"
        for category, content in zip(heldout.CATEGORIES,
                                     (b"a = 1\n" * 16, b'{"b":4}\n' * 12, bytes(range(96)))):
            directory = self.root / category
            directory.mkdir(parents=True)
            (directory / "data").write_bytes(content)

    def test_deterministic_plan_pins_source_files_and_samples(self):
        digest = heldout.freeze(self.root, self.manifest, [32, 48, 64])
        self.assertEqual(digest, heldout.freeze(self.root, self.output, [32, 48, 64]))
        self.assertEqual(self.manifest.read_bytes(), self.output.read_bytes())
        self.assertEqual(digest, hashlib.sha256(self.manifest.read_bytes()).hexdigest())
        plan = json.loads(self.manifest.read_bytes())
        for file in plan["files"]:
            data = (self.root / file["path"]).read_bytes()
            self.assertEqual(file["sha256"], hashlib.sha256(data).hexdigest())
            self.assertEqual([s["length"] for s in file["fragments"]], [32, 48, 64])
            for sample in file["fragments"]:
                start, length = sample["offset"], sample["length"]
                fragment = data[start:start + length]
                self.assertEqual(len(fragment), length)
                self.assertEqual(sample["sha256"], hashlib.sha256(fragment).hexdigest())
        with self.assertRaises(FileExistsError):
            heldout.freeze(self.root, self.manifest, [32])

    def test_entire_corpus_validated_before_search(self):
        heldout.freeze(self.root, self.manifest, [32])
        with patch.object(heldout, "measure", side_effect=AssertionError("search started")):
            with self.assertRaisesRegex(ValueError, "digest mismatch"):
                heldout.evaluate(self.root, self.manifest, self.output, manifest_sha256="0" * 64)
            data = self.manifest.read_bytes()
            plan = json.loads(data)
            plan["files"][0]["fragments"][0]["offset"] += 1
            self.manifest.write_bytes(heldout._json(plan))
            with self.assertRaisesRegex(ValueError, "changed"):
                heldout.evaluate(self.root, self.manifest, self.output)
            self.manifest.write_bytes(data)
            with (self.root / "binary/data").open("ab") as stream:
                stream.write(b"x")
            with self.assertRaisesRegex(ValueError, "changed"):
                heldout.evaluate(self.root, self.manifest, self.output)
        self.assertFalse(self.output.exists())

    def test_filtering_or_reweighting_inputs_is_rejected(self):
        for lengths in ([31], [65], [32, 32], [], [64, 32]):
            with self.assertRaises(ValueError):
                heldout.freeze(self.root, self.manifest, lengths)
        with self.assertRaisesRegex(ValueError, "outside"):
            heldout.freeze(self.root, self.root / "data.json", [32])
        path = self.root / "binary/data"
        path.write_bytes((self.root / "source/data").read_bytes())
        with self.assertRaisesRegex(ValueError, "duplicate"):
            heldout.freeze(self.root, self.manifest, [32])
        path.write_bytes(b"short")
        with self.assertRaisesRegex(ValueError, "too short"):
            heldout.freeze(self.root, self.manifest, [32])
        path.unlink()
        with self.assertRaisesRegex(ValueError, "no files"):
            heldout.freeze(self.root, self.manifest, [32])

    def test_pair_controls_before_summing_complete_bytes(self):
        def row(candidate, lr, rl, forward, reverse):
            sizes = dict(anchor=candidate, LR=lr, RL=rl, forward=forward, reverse=reverse)
            sizes.update({"pinned-forward": 40, "pinned-reverse": 39})
            return dict(size=32, modes={
                k: dict(effective_frame_bytes=v, raw_selected=v == 40) for k, v in sizes.items()
            })

        summary = heldout.summarize([row(22, 24, 30, 40, 23), row(27, 34, 27, 25, 40),
                                     row(39, 40, 40, 40, 40)])
        self.assertEqual(summary["joint_wins"], 1)
        self.assertEqual(summary["effective_frame_bytes"]["best_fixed"], 91)
        self.assertEqual(summary["effective_frame_bytes"]["best_directional"], 87)
        self.assertEqual(summary["raw_selections"]["best_fixed"], 1)
        self.assertEqual(summary["adaptive_vs"]["best_directional"],
                         dict(wins=1, losses=1, ties=1, bytes_saved=-1))

    def test_end_to_end_keeps_all_modes_windows_and_files(self):
        digest = heldout.freeze(self.root, self.manifest, [32])
        heldout.evaluate(self.root, self.manifest, self.output, manifest_sha256=digest)
        report = json.loads(self.output.read_bytes())
        self.assertEqual(report["manifest_sha256"], digest)
        self.assertEqual(len(report["rows"]), 9)
        self.assertEqual(set(report["windows"]), {"2", "4", "8"})
        for w, summary in report["windows"].items():
            self.assertEqual(len(summary["by_file"]), 3)
            self.assertEqual(summary["input_bytes"], 96)
            self.assertEqual(summary["by_file"]["binary/data"]["raw_selections"]["anchor"], 1)
            rows = [row for row in report["rows"] if row["window"] == int(w)]
            self.assertEqual(len(rows), 3)
            for row in rows:
                self.assertEqual(len(row["modes"]), 11)
                self.assertEqual(row["reference_budget"], 4 + 2 * int(w))
                data = (self.root / row["label"]).read_bytes()
                self.assertEqual(bytes.fromhex(row["data_hex"]), data[row["offset"]:row["offset"]+32])
            for metric, name in [("gain_vs_all_directional", "best_directional"),
                                 ("adaptive_gain_vs_fixed", "best_fixed")]:
                self.assertEqual(summary["adaptive_vs"][name]["bytes_saved"],
                                 sum(row["metrics"][metric] for row in rows))
        with self.assertRaises(FileExistsError):
            heldout.evaluate(self.root, self.manifest, self.output)
        def replay():
            return heldout.verify(self.root, self.manifest, self.output, manifest_sha256=digest)

        self.assertEqual(replay(), report["windows"])
        report["windows"]["2"]["joint_wins"] += 1
        self.output.write_bytes(heldout._json(report))
        with self.assertRaisesRegex(ValueError, "summaries"):
            replay()
        report["rows"].pop()
        self.output.write_bytes(heldout._json(report))
        with self.assertRaisesRegex(ValueError, "missing or extra"):
            replay()


if __name__ == "__main__":
    unittest.main()
