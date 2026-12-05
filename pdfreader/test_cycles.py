"""Cyclic /Prev chains and /Parent chains must fail fast instead of hanging."""
import contextlib
import io
import signal
import unittest
from collections import OrderedDict

from . import PDFDocument, SimplePDFViewer
from .exceptions import ParserException
from .viewer.resources import Resources

from .viewer.test_glyph_diagnostics import _object, _pdf, _stream


class _Timeout(AssertionError):
    pass


@contextlib.contextmanager
def time_limit(seconds=10):
    """Fails the test instead of hanging; without SIGALRM (Windows) it is a no-op."""
    if not hasattr(signal, "SIGALRM"):
        yield
        return

    def on_alarm(signum, frame):
        raise _Timeout("did not finish in {} seconds".format(seconds))

    previous = signal.signal(signal.SIGALRM, on_alarm)
    signal.alarm(seconds)
    try:
        yield
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, previous)


def classic_pdf(sections):
    """A file with one classic xref section per entry of ``sections``.

    Each entry is the /Prev value of that section's trailer: ``None`` for no /Prev, an
    ``int`` for a fixed offset or a section index (``("section", n)``) for the offset of
    section ``n``. The last section is the one ``startxref`` points at.
    """
    body = bytearray(b"%PDF-1.4\n")
    offsets = {}
    for number, content in (
        (1, b"<< /Type /Catalog /Pages 2 0 R >>"),
        (2, b"<< /Type /Pages /Kids [] /Count 0 >>"),
    ):
        offsets[number] = len(body)
        body += _object(number, content)

    table = b"xref\n0 3\n0000000000 65535 f \n"
    for number in (1, 2):
        table += "{:010d} 00000 n \n".format(offsets[number]).encode("ascii")
    # section offsets do not depend on the /Prev values: pad them to a fixed width
    trailer_template = b"trailer\n<< /Size 3 /Root 1 0 R%s >>\n"
    section_offsets = []
    position = len(body)
    for prev in sections:
        section_offsets.append(position)
        position += len(table) + len(trailer_template % (b"" if prev is None else b" /Prev 0000000000"))
    out = bytearray(body)
    for prev in sections:
        if prev is None:
            extra = b""
        elif isinstance(prev, tuple):
            extra = " /Prev {:010d}".format(section_offsets[prev[1]]).encode("ascii")
        else:
            extra = " /Prev {:010d}".format(prev).encode("ascii")
        out += table + trailer_template % extra
    out += b"startxref\n" + str(section_offsets[-1]).encode("ascii") + b"\n%%EOF\n"
    return bytes(out)


class PrevCycleTests(unittest.TestCase):

    def test_well_formed_chain_still_opens(self):
        data = classic_pdf([None, ("section", 0)])
        with time_limit():
            self.assertEqual(len(PDFDocument(io.BytesIO(data)).trailer.xrefs), 2)

    def test_section_pointing_at_itself(self):
        data = classic_pdf([("section", 0)])
        with time_limit(), self.assertRaisesRegex(ParserException, "Cyclic xref chain"):
            PDFDocument(io.BytesIO(data))

    def test_two_sections_pointing_at_each_other(self):
        data = classic_pdf([("section", 1), ("section", 0)])
        with time_limit(), self.assertRaisesRegex(ParserException, "Cyclic xref chain"):
            PDFDocument(io.BytesIO(data))

    def test_xref_stream_pointing_at_itself(self):
        out = bytearray(b"%PDF-1.5\n")
        offsets = {}
        for number, content in (
            (1, b"<< /Type /Catalog /Pages 2 0 R >>"),
            (2, b"<< /Type /Pages /Kids [] /Count 0 >>"),
        ):
            offsets[number] = len(out)
            out += _object(number, content)
        xref_at = len(out)
        rows = b"\x00\x00\x00\x00\x00\xff"
        for number in (1, 2):
            rows += b"\x01" + offsets[number].to_bytes(4, "big") + b"\x00"
        rows += b"\x01" + xref_at.to_bytes(4, "big") + b"\x00"
        out += _object(3, _stream(
            rows, prefix="/Type /XRef /Size 4 /W [1 4 1] /Root 1 0 R /Prev {}".format(xref_at).encode("ascii")))
        out += b"startxref\n" + str(xref_at).encode("ascii") + b"\n%%EOF\n"
        with time_limit(), self.assertRaisesRegex(ParserException, "Cyclic xref chain"):
            PDFDocument(io.BytesIO(bytes(out)))


def parent_pdf(parent_of_2=b"/Parent 6 0 R", parent_of_6=b"/Parent 2 0 R"):
    objects = OrderedDict()
    objects[1] = b"<< /Type /Catalog /Pages 2 0 R >>"
    objects[2] = b"<< /Type /Pages /Kids [3 0 R] /Count 1 " + parent_of_2 + b" >>"
    objects[3] = (
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 100 100] "
        b"/Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>"
    )
    objects[4] = _stream(b"BT /F1 12 Tf (A) Tj ET")
    objects[5] = b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"
    objects[6] = b"<< /Type /Pages /Kids [2 0 R] /Count 1 " + parent_of_6 + b" >>"
    return _pdf(objects)


class ParentCycleTests(unittest.TestCase):

    def test_cyclic_parent_chain_raises(self):
        with time_limit(), self.assertRaisesRegex(ParserException, "Cyclic page tree"):
            SimplePDFViewer(io.BytesIO(parent_pdf())).render()

    def test_self_parent_raises(self):
        data = parent_pdf(parent_of_2=b"/Parent 2 0 R")
        with time_limit(), self.assertRaisesRegex(ParserException, "Cyclic page tree"):
            SimplePDFViewer(io.BytesIO(data)).render()

    def test_cyclic_parent_chain_raises_for_every_resource_path(self):
        document = PDFDocument(io.BytesIO(parent_pdf()))
        page = next(document.pages())
        for kwargs in ({}, {"lazy": True}):
            with self.subTest(**kwargs):
                with time_limit(), self.assertRaisesRegex(ParserException, "Cyclic page tree"):
                    Resources.from_page(page, **kwargs)

    def test_ordinary_parent_chain_still_renders(self):
        viewer = SimplePDFViewer(io.BytesIO(parent_pdf(parent_of_6=b"")))
        with time_limit():
            viewer.render()
        self.assertEqual(viewer.canvas.strings, ["A"])


if __name__ == "__main__":
    unittest.main()
