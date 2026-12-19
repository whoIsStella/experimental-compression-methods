"""Exercise each native binary. Set PPC_CPP and optionally PPC_RUST."""

import os
from pathlib import Path
import subprocess
import tempfile
import unittest


class CliIO:
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.raw = bytes(range(256)) * 3
        self.source = self.root / "source"
        self.source.write_bytes(self.raw)
        self.output = self.root / "output"
        self.output.write_bytes(b"keep me")

    def invoke(self, *args, ok=True, **kwargs):
        kwargs.setdefault("stdout", subprocess.PIPE)
        result = subprocess.run(
            [self.binary, *args], stderr=subprocess.PIPE, timeout=15, **kwargs
        )
        if ok:
            self.assertEqual(result.returncode, 0, result.stderr)
        else:
            self.assertGreater(result.returncode, 0, result.stderr)
            self.assertTrue(result.stderr)
        return result

    def assert_preserved(self):
        self.assertEqual(self.output.read_bytes(), b"keep me")
        self.assertEqual(self.source.read_bytes(), self.raw)
        self.assertEqual(list(self.root.glob(".ppc-*")), [])

    def test_named_round_trip_and_replacement(self):
        # A second link still sees the original inode after an atomic rename.
        old = self.root / "old"
        os.link(self.output, old)
        self.invoke("c", self.source, self.output)
        self.assertEqual(old.read_bytes(), b"keep me")
        restored = self.root / "restored"
        self.invoke("d", self.output, restored)
        self.assertEqual(restored.read_bytes(), self.raw)
        self.assertEqual(list(self.root.glob(".ppc-*")), [])
        if os.name == "posix":
            self.assertEqual(self.output.stat().st_mode & 0o077, 0)

    def test_binary_pipes_and_exact_limit(self):
        for data in (b"", self.raw):
            encoded = self.invoke("c", "-", "-", input=data).stdout
            decoded = self.invoke(
                "d", "--max-output-bytes", str(len(data)), "-", "-", input=encoded
            )
            self.assertEqual(decoded.stdout, data)

    def test_decode_errors_preserve_output(self):
        encoded = self.invoke("c", self.source, "-").stdout
        self.invoke("d", "-", self.output, input=encoded[:-1], ok=False)
        self.assert_preserved()
        self.invoke(
            "d", "--max-output-bytes", str(len(self.raw) - 1), "-", self.output,
            input=encoded, ok=False,
        )
        self.assert_preserved()

    def test_invalid_options(self):
        for mode, value in (("d", ""), ("d", "-1"), ("d", "+8"), ("d", "1x"),
                            ("d", str(1 << 64)), ("c", "32")):
            with self.subTest(mode=mode, value=value):
                result = self.invoke(
                    mode, "--max-output-bytes", value, self.source, self.output, ok=False
                )
                self.assertEqual(result.returncode, 2)
                self.assert_preserved()

    def test_read_errors_preserve_output(self):
        for source in (self.root, self.root / "missing"):
            self.invoke("c", source, self.output, ok=False)
            self.assert_preserved()

    def test_reject_same_file(self):
        self.invoke("c", self.source, self.source, ok=False)
        self.assert_preserved()

    @unittest.skipUnless(os.name == "posix", "Unix file identities")
    def test_reject_aliases_and_nonregular_output(self):
        hardlink = self.root / "hardlink"
        os.link(self.source, hardlink)
        symlink = self.root / "symlink"
        symlink.symlink_to(self.output)
        dangling = self.root / "dangling"
        dangling.symlink_to(self.root / "absent")
        for target in (hardlink, symlink, dangling, self.root):
            self.invoke("c", self.source, target, ok=False)
            self.assert_preserved()
        self.assertTrue(os.path.samefile(self.source, hardlink))
        self.assertTrue(symlink.is_symlink())
        self.assertTrue(dangling.is_symlink())
        self.assertFalse(dangling.exists())
        with self.source.open("rb") as stream:
            self.invoke("c", "-", hardlink, stdin=stream, ok=False)
        with self.source.open("ab") as stream:
            self.invoke("c", self.source, "-", stdout=stream, ok=False)
        self.assert_preserved()

    @unittest.skipUnless(Path("/dev/full").is_char_device(), "needs /dev/full")
    def test_full_stdout_reports_errors(self):
        # Small writes can fail only at flush. Larger writes can fail immediately.
        with open("/dev/full", "wb") as sink:
            for data in (b"abc", bytes(range(256)) * 4096):
                self.invoke("c", "-", "-", input=data, stdout=sink, ok=False)

    @unittest.skipUnless(os.name == "posix", "needs RLIMIT_FSIZE")
    def test_failed_file_write_preserves_existing_output(self):
        import resource
        import signal

        def limit_file_size():
            signal.signal(signal.SIGXFSZ, signal.SIG_IGN)
            resource.setrlimit(resource.RLIMIT_FSIZE, (8, 8))

        self.invoke("c", self.source, self.output, preexec_fn=limit_file_size, ok=False)
        self.assert_preserved()


class CppCliTests(CliIO, unittest.TestCase):
    binary = os.environ.get("PPC_CPP", Path(__file__).resolve().parents[1] / "build/ppc")


if os.environ.get("PPC_RUST"):
    class RustCliTests(CliIO, unittest.TestCase):
        binary = os.environ["PPC_RUST"]


if __name__ == "__main__":
    unittest.main()
