import io
import unittest

from .canvas import SimpleCanvas
from .simple import SimplePDFViewer


def _pdf(content):
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 100 100] "
        b"/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica "
        b"/Encoding /WinAnsiEncoding >>",
        b"<< /Length " + str(len(content)).encode() + b" >>\nstream\n"
        + content + b"\nendstream",
    ]
    data = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, 1):
        offsets.append(len(data))
        data += str(number).encode() + b" 0 obj\n" + body + b"\nendobj\n"
    start = len(data)
    data += b"xref\n0 " + str(len(objects) + 1).encode() + b"\n"
    data += b"0000000000 65535 f \n"
    for offset in offsets:
        data += "{:010d} 00000 n \n".format(offset).encode()
    data += (b"trailer\n<< /Size " + str(len(objects) + 1).encode()
             + b" /Root 1 0 R >>\nstartxref\n" + str(start).encode()
             + b"\n%%EOF\n")
    return bytes(data)


class CanvasTextContentTests(unittest.TestCase):

    def test_new_canvas_has_empty_text_content(self):
        self.assertEqual(SimpleCanvas().text_content, "")

    def test_text_content_can_be_extended_and_replaced(self):
        canvas = SimpleCanvas()
        canvas.text_content += "one"
        canvas.text_content += " two"
        self.assertEqual(canvas.text_content, "one two")
        canvas.text_content = "three"
        self.assertEqual(canvas.text_content, "three")
        canvas.reset()
        self.assertEqual(canvas.text_content, "")

    def test_copy_does_not_share_text_content(self):
        canvas = SimpleCanvas()
        canvas.text_content += "a"
        canvas.text_content += "b"
        other = canvas.copy()
        canvas.text_content += "c"
        other.text_content += "d"
        self.assertEqual(canvas.text_content, "abc")
        self.assertEqual(other.text_content, "abd")

    def test_text_content_is_a_string_while_rendering_many_operators(self):
        content = b"BT /F1 12 Tf " + b"(ab) Tj 1 0 Td " * 500 + b"ET"
        viewer = SimplePDFViewer(io.BytesIO(_pdf(content)))
        viewer.render()
        text = viewer.canvas.text_content
        self.assertIsInstance(text, str)
        self.assertEqual(text.count("(ab) Tj"), 500)
        self.assertEqual(text.count("1 0 Td"), 500)
        self.assertTrue(text.startswith("\n BT"))
        self.assertTrue(text.endswith("\n ET"))
        self.assertEqual(viewer.canvas.strings, ["ab"] * 500)
        # Reading it again, or navigating back to the page, gives the same
        # text.
        self.assertEqual(viewer.canvas.text_content, text)
        viewer.navigate(1)
        viewer.render()
        self.assertEqual(viewer.canvas.text_content, text)


if __name__ == '__main__':
    unittest.main()
