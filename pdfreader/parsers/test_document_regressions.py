import os
import unittest

from ..document import PDFDocument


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


if __name__ == '__main__':
    unittest.main()
