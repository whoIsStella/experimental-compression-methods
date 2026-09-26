import contextlib
import io
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from anchor_compression.cli import main
from anchor_compression.search import exact_forward_parse


class CliSliceTests(unittest.TestCase):
    def test_reads_only_requested_slice(self):
        corpus = b"XXABBABAABYY"
        for offset, length in ((0, 4), (2, 6), (10, 48), (2, None)):
            with self.subTest(offset=offset, length=length):
                stream = io.BytesIO(corpus)
                output = io.StringIO()
                argv = ["cli", "corpus.bin", "--offset", str(offset),
                        "--anchor-length", "2", "--min-match", "2"]
                if length is not None:
                    argv += ["--length", str(length)]
                requested = 48 if length is None else length
                expected = corpus[offset:offset + requested]
                with patch("sys.argv", argv), \
                     patch.object(Path, "open", return_value=stream), \
                     patch.object(stream, "seek", wraps=stream.seek) as seek, \
                     patch.object(stream, "read", wraps=stream.read) as read, \
                     contextlib.redirect_stdout(output):
                    main()
                    seek.assert_called_once_with(offset)
                    read.assert_called_once_with(requested)
                self.assertTrue(stream.closed)
                result = json.loads(output.getvalue())
                self.assertEqual(result["offset"], offset)
                self.assertEqual(result["length"], len(expected))
                self.assertEqual(result["forward"],
                                 exact_forward_parse(expected, min_match=2).as_dict())

    def test_empty_slice_keeps_existing_error(self):
        for offset, length in ((0, 0), (4, 2), (20, 2)):
            with self.subTest(offset=offset, length=length):
                stream = io.BytesIO(b"ABCD")
                with patch("sys.argv", ["cli", "corpus.bin", "--offset", str(offset),
                                        "--length", str(length)]), \
                     patch.object(Path, "open", return_value=stream), \
                     self.assertRaisesRegex(SystemExit, "selected slice is empty"):
                    main()
                self.assertTrue(stream.closed)

    def test_negative_bounds_rejected_before_opening_input(self):
        for option in ("--offset", "--length"):
            with self.subTest(option=option):
                error = io.StringIO()
                with patch("sys.argv", ["cli", "corpus.bin", option, "-1"]), \
                     patch.object(Path, "open") as open_input, \
                     contextlib.redirect_stderr(error), \
                     self.assertRaises(SystemExit) as raised:
                    main()
                self.assertEqual(raised.exception.code, 2)
                self.assertIn(option + " must be non-negative", error.getvalue())
                open_input.assert_not_called()
