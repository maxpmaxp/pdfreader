import unittest
from collections import OrderedDict
from io import BytesIO

from .simple import SimplePDFViewer
from .test_glyph_diagnostics import _pdf, _stream


def contents_array_pdf(*streams):
    objects = OrderedDict()
    objects[1] = b"<< /Type /Catalog /Pages 2 0 R >>"
    objects[2] = b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>"
    refs = " ".join("{} 0 R".format(10 + i) for i in range(len(streams)))
    objects[3] = (
        "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 100 100] "
        "/Resources << /Font << /F1 4 0 R >> >> /Contents [{}] >>".format(refs)
    ).encode("ascii")
    objects[4] = b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"
    for index, body in enumerate(streams):
        objects[10 + index] = _stream(body)
    return _pdf(objects)


class ContentsArrayJoinTests(unittest.TestCase):

    def strings(self, *streams):
        viewer = SimplePDFViewer(BytesIO(contents_array_pdf(*streams)))
        viewer.render()
        return viewer.canvas.strings

    def test_operator_and_operand_at_the_stream_boundary_do_not_fuse(self):
        # "Tj" and "0" would read as the unknown operator "Tj0" without a separator
        self.assertEqual(
            self.strings(b"BT /F1 12 Tf (A) Tj", b"0 -14 Td (B) Tj ET"),
            ["A", "B"],
        )

    def test_trailing_comment_does_not_swallow_the_next_stream(self):
        self.assertEqual(
            self.strings(b"BT /F1 12 Tf (A) Tj % no newline", b"0 -14 Td (B) Tj ET"),
            ["A", "B"],
        )

    def test_single_stream_is_unchanged(self):
        self.assertEqual(self.strings(b"BT /F1 12 Tf (A) Tj ET"), ["A"])


if __name__ == "__main__":
    unittest.main()
