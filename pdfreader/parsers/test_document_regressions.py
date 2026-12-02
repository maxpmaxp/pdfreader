import os
import unittest

from ..document import PDFDocument


class LinearizedPDFRegressionTest(unittest.TestCase):

    def test_missing_object_trailer_fallback_returns_none(self):
        project_root = os.path.dirname(os.path.dirname(os.path.dirname(__file__)))
        path = os.path.join(project_root, 'doc', 'examples', 'pdfs', 'example-form.pdf')

        with open(path, 'rb') as stream:
            self.assertIn(b'/Linearized', stream.read(2048))
            stream.seek(0)
            document = PDFDocument(stream)

            value = document.parser.locate_backwards_from_trailer(999, 0)

        self.assertIsNone(value)


if __name__ == '__main__':
    unittest.main()
