import io
import os
import unittest
from unittest import mock

from ..document import PDFDocument
from ..exceptions import ParserException


class LinearizedPDFRegressionTest(unittest.TestCase):

    def test_missing_object_trailer_fallback_returns_none(self):
        project_root = os.path.dirname(os.path.dirname(os.path.dirname(__file__)))
        path = os.path.join(project_root, 'doc', 'examples', 'pdfs', 'maple-hollow-registration-packet.pdf')

        with open(path, 'rb') as stream:
            data = stream.read()
            self.assertIn(b'/Linearized', data[:2048])
            # The sample relies on cross-reference and object streams.
            self.assertIn(b'/Type /XRef', data)
            self.assertIn(b'/Type /ObjStm', data)
            stream.seek(0)
            document = PDFDocument(stream)

            # The final startxref points at the first-page cross-reference
            # stream near the top, so the backwards scan from there reaches
            # the start of the file (issue 135 raised TypeError).
            self.assertLess(document.parser.xref_offset(), 2048)
            value = document.parser.locate_backwards_from_trailer(999, 0)

        self.assertIsNone(value)


class XRefStreamWithoutTypeTest(unittest.TestCase):

    def test_stream_without_type_at_startxref_raises_parser_exception(self):
        data = (
            b'%PDF-1.5\n1 0 obj\n<< /Length 0 >>\nstream\n\nendstream\nendobj\n'
            b'startxref\n9\n%%EOF\n'
        )

        with self.assertRaises(ParserException) as caught:
            PDFDocument(io.BytesIO(data))

        self.assertTrue(caught.exception.recovery_action)


class BackwardsLookupStateTest(unittest.TestCase):
    """A failed backwards lookup must leave the parser where it found it."""

    @staticmethod
    def small_document():
        body = (
            b'%PDF-1.4\n'
            b'1 0 obj\n<</Type/Catalog>>\nendobj\n'
            b'2 0 obj\n<</A 1>>\nendobj\n'
        )
        data = body + (
            b'xref\n0 1\n0000000000 65535 f \n'
            b'trailer\n<</Root 1 0 R/Size 3>>\n'
            b'startxref\n' + str(len(body)).encode() + b'\n%%EOF\n'
        )
        return PDFDocument(io.BytesIO(data))

    def assert_state_preserved(self, parser, num):
        parser.reset(5)
        before = parser.get_state()
        position = parser.buffer.position

        value = parser.locate_backwards_from_trailer(num, 0)

        self.assertIsNone(value)
        self.assertEqual(parser.get_state(), before)
        self.assertEqual(parser.buffer.position, position)

    def test_state_restored_when_scan_runs_out_of_objects(self):
        # Issue 135 path: the scan raises TypeError.
        parser = self.small_document().parser
        with mock.patch('logging.debug') as debug:
            self.assert_state_preserved(parser, 999)
        self.assertTrue(debug.called)

    def test_state_restored_when_scan_reaches_the_file_start_linearized(self):
        path = os.path.join(
            os.path.dirname(os.path.dirname(os.path.dirname(__file__))),
            'doc', 'examples', 'pdfs', 'maple-hollow-registration-packet.pdf')
        with open(path, 'rb') as stream:
            document = PDFDocument(stream)
            self.assert_state_preserved(document.parser, 999)

    def test_state_restored_when_header_read_is_short(self):
        parser = self.small_document().parser
        original_read = parser.read
        reads = []

        def read(n):
            reads.append(n)
            # the header read after the backwards skips is truncated
            return original_read(n) if len(reads) < 3 else b'x'

        with mock.patch.object(parser, 'read', side_effect=read):
            self.assert_state_preserved(parser, 999)
        self.assertGreater(len(reads), 1)

    def test_state_restored_and_object_registered_on_success(self):
        parser = self.small_document().parser
        parser.reset(5)
        before = parser.get_state()

        value = parser.locate_backwards_from_trailer(2, 0)

        self.assertEqual(value, {'A': 1})
        self.assertEqual(parser.get_state(), before)


if __name__ == '__main__':
    unittest.main()
