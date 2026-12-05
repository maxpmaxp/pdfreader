import io
import unittest
import zlib
from collections import OrderedDict
from unittest import mock

from .. import PDFDocument, SimplePDFViewer
from ..viewer.test_glyph_diagnostics import _pdf, _stream
from ..exceptions import FilterException, FilterLimitError
from . import apply_filter, limits
from .test_lzw import lzw_encode


def limited(size):
    return mock.patch.object(limits, "MAX_DECODED_SIZE", size)


class TestDecodedSizeLimit(unittest.TestCase):

    def test_default_is_generous_but_finite(self):
        self.assertEqual(limits.MAX_DECODED_SIZE, 512 * 1024 * 1024)

    def test_error_is_a_filter_exception(self):
        self.assertTrue(issubclass(FilterLimitError, FilterException))

    def test_flate_over_the_limit(self):
        data = zlib.compress(bytes(100000))
        with limited(99999):
            with self.assertRaises(FilterLimitError) as raised:
                apply_filter("FlateDecode", data, {})
        self.assertEqual(raised.exception.filter, "FlateDecode")
        self.assertIn("MAX_DECODED_SIZE", str(raised.exception) + raised.exception.recovery_action)

    def test_flate_at_the_limit(self):
        data = zlib.compress(bytes(100000))
        with limited(100000):
            self.assertEqual(len(apply_filter("Fl", data, {})), 100000)

    def test_flate_bomb_does_not_allocate_its_output(self):
        data = zlib.compress(bytes(50 * 1024 * 1024), 9)
        with limited(1024 * 1024):
            with self.assertRaises(FilterLimitError):
                apply_filter("FlateDecode", data, {})

    def test_flate_limit_applies_before_predictors(self):
        data = zlib.compress(bytes(100000))
        with limited(1000):
            with self.assertRaises(FilterLimitError):
                apply_filter("FlateDecode", data, {"Predictor": 12, "Columns": 99})

    def test_flate_without_limit(self):
        data = zlib.compress(bytes(100000))
        with limited(None):
            self.assertEqual(len(apply_filter("FlateDecode", data, {})), 100000)

    def test_flate_damaged_streams(self):
        good = zlib.compress(b"sample data" * 100)
        for data in (b"BROKEN_STREAM", b""):
            with self.subTest(data=data[:10]), self.assertLogs(level="WARNING"):
                self.assertEqual(apply_filter("FlateDecode", data, {}), b"")
        with self.assertLogs(level="WARNING"):
            truncated = apply_filter("FlateDecode", good[:-10], {})
        self.assertTrue(truncated)
        self.assertEqual(truncated, (b"sample data" * 100)[:len(truncated)])
        self.assertEqual(apply_filter("FlateDecode", good + b"trailing", {}), b"sample data" * 100)

    def test_lzw_over_the_limit(self):
        data = lzw_encode(bytes(100000))
        with limited(99999):
            with self.assertRaises(FilterLimitError) as raised:
                apply_filter("LZWDecode", data, {})
        self.assertEqual(raised.exception.filter, "LZWDecode")
        with limited(100000):
            self.assertEqual(apply_filter("LZW", data, {}), bytes(100000))
        with limited(None):
            self.assertEqual(apply_filter("LZW", data, {}), bytes(100000))

    def test_runlength_over_the_limit(self):
        # 128 repeats of a byte per two bytes of data
        data = bytes([129, 0]) * 1000 + bytes([128])
        with limited(128 * 1000 - 1):
            with self.assertRaises(FilterLimitError) as raised:
                apply_filter("RunLengthDecode", data, {})
        self.assertEqual(raised.exception.filter, "RunLengthDecode")
        with limited(128 * 1000):
            self.assertEqual(apply_filter("RL", data, {}), bytes(128000))
        with limited(None):
            self.assertEqual(apply_filter("RL", data, {}), bytes(128000))

    def test_runlength_literal_runs_over_the_limit(self):
        data = bytes([9]) + b"0123456789" + bytes([128])
        with limited(9):
            with self.assertRaises(FilterLimitError):
                apply_filter("RunLengthDecode", data, {})
        with limited(10):
            self.assertEqual(apply_filter("RunLengthDecode", data, {}), b"0123456789")

    def test_document_and_viewer_report_the_limit(self):
        bomb = zlib.compress(bytes(2 * 1024 * 1024), 9)
        objects = OrderedDict()
        objects[1] = b"<< /Type /Catalog /Pages 2 0 R >>"
        objects[2] = b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>"
        objects[3] = b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 9 9] /Contents 4 0 R >>"
        objects[4] = _stream(bomb, prefix=b"/Filter /FlateDecode")
        data = _pdf(objects)
        with limited(1024 * 1024):
            page = next(PDFDocument(io.BytesIO(data)).pages())
            with self.assertLogs(level="ERROR"), self.assertRaises(FilterLimitError):
                page.Contents.filtered
            with self.assertLogs(level="ERROR"), self.assertRaises(FilterLimitError):
                SimplePDFViewer(io.BytesIO(data)).render()


if __name__ == "__main__":
    unittest.main()
