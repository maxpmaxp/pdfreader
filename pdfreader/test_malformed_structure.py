"""Malformed /Info and root /Count: no AttributeError, no trust in the declared count."""
import io
import json
import sys
import tracemalloc
import unittest
from collections import OrderedDict
from io import StringIO
from unittest.mock import patch

from . import PDFDocument, cli
from .viewer.test_glyph_diagnostics import _pdf, _stream


def pdf_with(count=b"1", pages=1, info=None, trailer_extra=b""):
    objects = OrderedDict()
    objects[1] = b"<< /Type /Catalog /Pages 2 0 R >>"
    kids = b" ".join(b"%d 0 R" % (10 + n) for n in range(pages))
    objects[2] = b"<< /Type /Pages /Kids [" + kids + b"] /Count " + count + b" >>"
    for n in range(pages):
        objects[10 + n] = b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 100 100] >>"
    for number, body in (info or {}).items():
        objects[number] = body
    data = _pdf(objects)
    if trailer_extra:
        data = data.replace(b"/Root 1 0 R", b"/Root 1 0 R " + trailer_extra)
    return data


class MetadataTest(unittest.TestCase):

    def metadata(self, trailer_extra, info=None):
        data = pdf_with(info=info, trailer_extra=trailer_extra)
        return PDFDocument(io.BytesIO(data)).metadata

    def test_well_formed_info(self):
        value = self.metadata(b"/Info 5 0 R", {5: b"<< /Title (Hello) >>"})
        self.assertEqual(value, {"Title": "Hello"})

    def test_direct_dictionary(self):
        value = self.metadata(b"/Info << /Title (Direct) >>")
        self.assertEqual(value, {"Title": "Direct"})

    def test_malformed_info_has_no_metadata(self):
        cases = (
            ("missing object", b"/Info 77 0 R", None),
            ("null object", b"/Info 5 0 R", {5: b"null"}),
            ("integer object", b"/Info 5 0 R", {5: b"42"}),
            ("array object", b"/Info 5 0 R", {5: b"[1 2]"}),
            ("direct integer", b"/Info 42", None),
            ("direct array", b"/Info [1 2]", None),
            ("direct name", b"/Info /X", None),
        )
        for label, extra, info in cases:
            with self.subTest(label):
                self.assertIsNone(self.metadata(extra, info))

    def test_repeated_calls_do_not_change_the_document(self):
        data = pdf_with(info={5: b"<< /Title (T) >>"}, trailer_extra=b"/Info 5 0 R")
        document = PDFDocument(io.BytesIO(data))
        first = document.metadata
        first["Title"] = "changed"
        self.assertEqual(document.metadata, {"Title": "T"})


class CLIPageCountTest(unittest.TestCase):

    def run_cli(self, data, *extra):
        stdout, stderr = StringIO(), StringIO()

        class Stdin(object):
            buffer = io.BytesIO(data)

            def fileno(self):
                raise io.UnsupportedOperation("fileno")

        with patch.object(sys, "stdin", Stdin()), patch.object(sys, "stdout", stdout), \
                patch.object(sys, "stderr", stderr):
            status = cli.main(["--json"] + list(extra) + ["-"])
        return status, stdout.getvalue(), stderr.getvalue()

    def test_wrong_counts_do_not_change_the_report(self):
        for count in (b"10000000", b"0", b"-5", b"1", b"2", b"(x)", b"1.5"):
            with self.subTest(count=count):
                status, output, error = self.run_cli(pdf_with(count=count, pages=3))
                self.assertEqual(0, status, error)
                report = json.loads(output)
                self.assertEqual(3, report["document"]["page_count"])
                self.assertEqual([1, 2, 3], report["selected_pages"])

    def test_page_selection_uses_the_real_count(self):
        data = pdf_with(count=b"10000000", pages=2)
        status, output, error = self.run_cli(data, "--pages", "2")
        self.assertEqual(0, status, error)
        self.assertEqual([2], json.loads(output)["selected_pages"])
        status, output, error = self.run_cli(data, "--pages", "3")
        self.assertEqual(2, status)
        self.assertIn("document has 2 pages", error)

    def test_huge_count_does_not_allocate(self):
        data = pdf_with(count=b"100000000", pages=1)
        tracemalloc.start()
        try:
            status, output, error = self.run_cli(data)
            peak = tracemalloc.get_traced_memory()[1]
        finally:
            tracemalloc.stop()
        self.assertEqual(0, status, error)
        self.assertLess(peak, 20 * 1024 * 1024)

    def test_damaged_page_tree_counts_the_pages_before_the_damage(self):
        # a node whose own /Kids is unusable still ends the traversal
        data = pdf_with(count=b"3", pages=2, info={12: b"<< /Type /Pages /Kids 7 >>"}).replace(
            b"/Kids [10 0 R 11 0 R]", b"/Kids [10 0 R 12 0 R 11 0 R]")
        status, output, error = self.run_cli(data)
        self.assertEqual(0, status, error)
        self.assertEqual(1, json.loads(output)["document"]["page_count"])

    def test_bad_kids_entry_is_skipped(self):
        data = pdf_with(count=b"3", pages=2).replace(b"/Kids [10 0 R 11 0 R]", b"/Kids [10 0 R 99 0 R 11 0 R]")
        status, output, error = self.run_cli(data)
        self.assertEqual(0, status, error)
        self.assertEqual(2, json.loads(output)["document"]["page_count"])

    def test_malformed_info_does_not_fail_the_report(self):
        data = pdf_with(info={5: b"[1 2]"}, trailer_extra=b"/Info 5 0 R")
        status, output, error = self.run_cli(data)
        self.assertEqual(0, status, error)
        self.assertIsNone(json.loads(output)["document"]["metadata"])


if __name__ == "__main__":
    unittest.main()
