import os
import re
import unittest

from pdfreader import PDFDocument, SimplePDFViewer


PDF_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(__file__))),
    "doc",
    "examples",
    "pdfs",
    "annotated-garden-notice.pdf",
)


class AnnotatedNoticeLayoutTestCase(unittest.TestCase):
    """The notice keeps the layout quirks of a desktop-exported PDF."""

    @classmethod
    def setUpClass(cls):
        with open(PDF_PATH, "rb") as stream:
            cls.raw = stream.read()

    def test_physical_layout_quirks(self):
        # content stream first, with an indirect /Length stored after it
        self.assertIn(b"\n4 0 obj\n<< /Length 5 0 R /Filter /FlateDecode >>", self.raw)
        self.assertLess(self.raw.index(b"\n4 0 obj"), self.raw.index(b"\n2 0 obj"))
        # Info dictionary is physically the last object but numbered 1
        self.assertGreater(self.raw.index(b"\n1 0 obj"), self.raw.index(b"\n34 0 obj"))
        self.assertIn(b"D:20230314091500Z00'00'", self.raw)
        self.assertTrue(self.raw.startswith(b"%PDF-1.3\n%"))

    def test_links_are_resolved_through_indirect_objects(self):
        with open(PDF_PATH, "rb") as stream:
            document = PDFDocument(stream)
            self.assertEqual("1.3", document.header.version)
            self.assertEqual(
                datetime_tuple(document.metadata["CreationDate"]),
                (2023, 3, 14, 9, 15),
            )
            page = next(document.pages())
            annotations = list(page.Annots)
            self.assertEqual(
                [b"http://www.example.org/marrowfield", b"http://example.com",
                 b"mailto:plots@example.org"],
                [annotation.A.URI for annotation in annotations],
            )
            for annotation in annotations:
                self.assertEqual("Link", annotation.Subtype)
                self.assertEqual([0, 0, 0], list(annotation.Border))
                self.assertEqual(4, len(annotation.Rect))
            # at least one rectangle uses fractional numbers
            self.assertTrue(any(
                str(value) != str(int(value))
                for annotation in annotations for value in annotation.Rect
            ))

    def test_text_is_split_into_kerned_fragments(self):
        with open(PDF_PATH, "rb") as stream:
            viewer = SimplePDFViewer(stream)
            viewer.render()
            strings = viewer.canvas.strings
        # short glyph groups and MacRoman 0xDE decoded as the fi ligature
        self.assertGreater(len(strings), 200)
        self.assertLessEqual(max(len(item) for item in strings[:60]), 2)
        text = "".join(strings)
        self.assertTrue(text.startswith("Ready for Spring Planting?"))
        self.assertIn("gate ofﬁce", text)
        self.assertIn("Marrowﬁeld Society", text)
        self.assertNotIn("http", text)


def datetime_tuple(value):
    return (value.year, value.month, value.day, value.hour, value.minute)


if __name__ == "__main__":
    unittest.main()
