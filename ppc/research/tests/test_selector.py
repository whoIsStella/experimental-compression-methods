"""Integration checks for the short-block compact selector."""
import csv
import io
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from diagnostics.selector import verify
from diagnostics.selector.decode import decode


@unittest.skipUnless(shutil.which("c++"), "C++17 required")
class SelectorTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.binary = Path(tmp.name) / "measure"
        cls.encoder = Path(tmp.name) / "encode"
        cls.oracle = Path(tmp.name) / "oracle"
        folder = Path(verify.__file__).parent
        flags = ["c++", "-std=c++17", "-O2"]
        subprocess.run([*flags, str(folder / "measure.cc"), "-lz", "-o", cls.binary], check=True)
        subprocess.run([*flags, str(folder / "encode.cc"), "-lz", "-o", cls.encoder], check=True)
        subprocess.run([*flags, str(folder.parent / "oracle.cc"), "-o", cls.oracle], check=True)
        cls.blocks = [bytes(range(32)), b"A"*48, b"abcdefgh"*8,
                      bytes(range(18))+bytes(range(8))+bytes(range(26,32)),
                      bytes(range(52))+bytes(range(5,17)), bytes(range(64))]
        batch = "".join(b.hex()+"\n" for b in cls.blocks)
        cls.table = subprocess.check_output([cls.binary], text=True, input=batch)
        cls.frames = {(int(r["id"]), int(r["window"]), r["policy"]): bytes.fromhex(r["frame"])
                      for r in csv.DictReader(io.StringIO(cls.table), delimiter="\t")}

    def test_exact_controls_and_residency(self):
        result = verify.verify(self.blocks, io.StringIO(self.table), self.oracle)
        self.assertEqual(result["oracle_pairs"], 18)
        self.assertEqual(result["frames"], 72)

    def test_only_strict_improvements_change_the_wire(self):
        for i in range(len(self.blocks)):
            for w in (2, 4, 8):
                d = self.frames[i, w, "directional"]
                s = self.frames[i, w, "selector"]
                if s != d:
                    self.assertLess(len(s), len(d))
                    self.assertEqual(s[:4], b"ACY1")
        self.assertEqual(len(self.frames[3, 4, "directional"]), 43)
        self.assertEqual(len(self.frames[3, 4, "selector"]), 39)
        self.assertEqual(len(self.frames[4, 8, "selector"]), 68)
        self.assertEqual(self.frames[0, 2, "selector"][10], 0)

    def test_standalone_codec_matches_benchmark(self):
        for (i, w, policy), frame in self.frames.items():
            self.assertEqual(decode(frame), self.blocks[i])
            if policy == "selector":
                packed = subprocess.check_output([self.encoder, str(w)], input=self.blocks[i])
                self.assertEqual(packed, frame)
        for width, n in ((3, 32), (4, 31), (8, 65)):
            run = subprocess.run([self.encoder, str(width)], input=b"x"*n, capture_output=True)
            self.assertNotEqual(run.returncode, 0)
            self.assertFalse(run.stdout)

    def test_reject_bad_frame_or_coverage(self):
        f = self.frames[3, 4, "selector"]
        for bad in (f[:-1], f[:6]+bytes([f[6]^1])+f[7:], f[:10]+b"\xff"+f[11:]):
            with self.assertRaises(ValueError):
                verify.replay(bad, self.blocks[3], 4)
            with self.assertRaises(ValueError):
                decode(bad)
        with self.assertRaises(ValueError):
            verify.replay(f, self.blocks[3], 8)
        lines = self.table.splitlines(keepends=True)
        for broken in (lines[:-1], lines + lines[1:2]):
            with self.assertRaises(ValueError):
                verify.read_frames(self.blocks, broken)

    def test_reject_out_of_domain(self):
        for text in ("", "00"*31, "00"*65, "a"*65, "0g"*32):
            run = subprocess.run([self.binary], text=True, input=text, capture_output=True)
            self.assertNotEqual(run.returncode, 0)
            self.assertFalse(run.stdout)
