import logging
import unittest
from collections import OrderedDict
from io import BytesIO

from pdfreader import PDFDocument, SimplePDFViewer

from .test_glyph_diagnostics import _pdf, _stream


def page_pdf(contents=b"", extra=None):
    """One-page document whose page dictionary carries the given /Contents entry."""
    objects = OrderedDict()
    objects[1] = b"<< /Type /Catalog /Pages 2 0 R >>"
    objects[2] = b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>"
    objects[3] = (
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 100 100] "
        b"/Resources << /Font << /F1 << /Type /Font /Subtype /Type1 "
        b"/BaseFont /Helvetica >> >> >> " + contents + b" >>"
    )
    for number, body in (extra or {}).items():
        objects[number] = body
    return _pdf(objects)


TEXT = _stream(b"BT /F1 12 Tf (Hello) Tj ET")


class BlankPageTests(unittest.TestCase):
    """A page without usable content is blank, not an error (ISO 32000-1, 7.7.3.3)."""

    def setUp(self):
        logging.disable(logging.CRITICAL)
        self.addCleanup(logging.disable, logging.NOTSET)

    def render(self, data):
        with SimplePDFViewer(BytesIO(data)) as viewer:
            viewer.render()
            return list(viewer.canvas.strings), viewer.stream

    def assert_blank(self, data):
        strings, stream = self.render(data)
        self.assertEqual(strings, [])
        self.assertEqual(stream, b"")

    def test_absent_contents(self):
        self.assert_blank(page_pdf())

    def test_null_contents(self):
        self.assert_blank(page_pdf(b"/Contents null"))

    def test_reference_to_null_object(self):
        self.assert_blank(page_pdf(b"/Contents 4 0 R", {4: b"null"}))

    def test_reference_to_missing_object(self):
        self.assert_blank(page_pdf(b"/Contents 9 0 R"))

    def test_empty_array(self):
        self.assert_blank(page_pdf(b"/Contents []"))

    def test_empty_stream(self):
        self.assert_blank(page_pdf(b"/Contents 4 0 R", {4: _stream(b"")}))

    def test_contents_of_unexpected_type(self):
        self.assert_blank(page_pdf(b"/Contents 42"))
        self.assert_blank(page_pdf(b"/Contents << /A 1 >>"))

    def test_array_skips_unusable_entries(self):
        data = page_pdf(
            b"/Contents [null 9 0 R 5 0 R 4 0 R 42]",
            {4: TEXT, 5: b"<< /A 1 >>"},
        )
        strings, stream = self.render(data)
        self.assertEqual(strings, ["Hello"])
        self.assertIn(b"Hello", stream)

    def test_skipped_entries_are_reported_in_one_warning(self):
        data = page_pdf(
            b"/Contents [null 9 0 R 5 0 R 4 0 R 42 43 44]",
            {4: TEXT, 5: b"<< /A 1 >>"},
        )
        logging.disable(logging.NOTSET)
        with self.assertLogs(level="WARNING") as captured:
            strings, _ = self.render(data)
        self.assertEqual(strings, ["Hello"])
        warnings = [r for r in captured.records if "Contents array" in r.getMessage()]
        self.assertEqual(len(warnings), 1)
        self.assertIn("skipped 6 entries", warnings[0].getMessage())

    def test_array_of_only_unusable_entries_is_blank(self):
        self.assert_blank(page_pdf(b"/Contents [null 9 0 R 42]"))

    def test_text_extraction_over_all_pages_continues_after_blank_page(self):
        objects = OrderedDict()
        objects[1] = b"<< /Type /Catalog /Pages 2 0 R >>"
        objects[2] = b"<< /Type /Pages /Kids [3 0 R 5 0 R] /Count 2 >>"
        objects[3] = b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 10 10] >>"
        objects[5] = (
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 100 100] "
            b"/Resources << /Font << /F1 << /Type /Font /Subtype /Type1 "
            b"/BaseFont /Helvetica >> >> >> /Contents 4 0 R >>"
        )
        objects[4] = TEXT
        data = _pdf(objects)
        found = []
        with SimplePDFViewer(BytesIO(data)) as viewer:
            for number in (1, 2):
                viewer.navigate(number)
                viewer.render()
                found.append(list(viewer.canvas.strings))
        self.assertEqual(found, [[], ["Hello"]])

    def test_document_api_reports_absent_contents_as_none(self):
        document = PDFDocument(BytesIO(page_pdf()))
        try:
            page = next(document.pages())
            self.assertIsNone(page.Contents)
        finally:
            document.close()


if __name__ == "__main__":
    unittest.main()
