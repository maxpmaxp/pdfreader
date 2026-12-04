import io
import unittest

from .. import SimplePDFViewer


def build_pdf(content):
    """Return a one page PDF (Helvetica, hand-built xref table) as bytes."""
    stream = b"<< /Length " + str(len(content)).encode("ascii") + b" >>\nstream\n" + content + b"\nendstream"
    bodies = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 200 200] "
        b"/Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>",
        stream,
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica "
        b"/Encoding /WinAnsiEncoding >>",
    ]
    data = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(bodies, 1):
        offsets.append(len(data))
        data += str(number).encode("ascii") + b" 0 obj\n" + body + b"\nendobj\n"
    xref = len(data)
    data += b"xref\n0 " + str(len(bodies) + 1).encode("ascii") + b"\n"
    data += b"0000000000 65535 f \n"
    for offset in offsets:
        data += "{:010d} 00000 n \n".format(offset).encode("ascii")
    data += (b"trailer\n<< /Size " + str(len(bodies) + 1).encode("ascii")
             + b" /Root 1 0 R >>\nstartxref\n" + str(xref).encode("ascii")
             + b"\n%%EOF\n")
    return bytes(data)


def render_strings(content):
    viewer = SimplePDFViewer(io.BytesIO(build_pdf(content)))
    viewer.render()
    return viewer.canvas.strings


class TextObjectRecoveryRenderTest(unittest.TestCase):
    """BT/ET recovery (#62) through a real render() of an in-memory PDF."""

    def test_well_formed_text_object(self):
        self.assertEqual(
            render_strings(b"BT /F1 12 Tf 10 100 Td (One) Tj ET"), ["One"])

    def test_nested_bt_recovers_and_following_text_decodes(self):
        content = (b"BT /F1 12 Tf 10 100 Td (First) Tj "
                   b"BT 10 80 Td (Second) Tj ET "
                   b"BT 10 60 Td (Third) Tj ET")
        with self.assertLogs("pdfreader.viewer.simple", level="DEBUG") as logs:
            strings = render_strings(content)

        self.assertEqual(strings, ["First", "Second", "Third"])
        self.assertEqual(
            sum("BT operator without enclosing ET" in m for m in logs.output), 1)

    def test_unmatched_et_recovers_and_following_text_decodes(self):
        content = (b"ET BT /F1 12 Tf 10 100 Td (After) Tj ET "
                   b"ET BT 10 80 Td (Again) Tj ET")
        with self.assertLogs("pdfreader.viewer.simple", level="DEBUG") as logs:
            strings = render_strings(content)

        self.assertEqual(strings, ["After", "Again"])
        self.assertEqual(
            sum("ET operator without corresponding BT" in m for m in logs.output), 2)

    def test_missing_final_et_still_yields_text(self):
        self.assertEqual(
            render_strings(b"BT /F1 12 Tf 10 100 Td (Open) Tj"), ["Open"])


if __name__ == "__main__":
    unittest.main()
