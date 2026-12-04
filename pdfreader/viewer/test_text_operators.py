import unittest
from collections import OrderedDict
from io import BytesIO

from pdfreader import UnknownGlyphError

from .canvas import SimpleCanvas
from .simple import SimplePDFViewer, TextOperatorsMixin
from .test_glyph_diagnostics import _pdf, _stream
from ..types.content import Operator


class TextOperatorsRegressionTest(unittest.TestCase):

    def setUp(self):
        self.viewer = TextOperatorsMixin()
        self.viewer.bracket_commands_stack = []

    def test_recovers_from_nested_bt_and_unmatched_et(self):
        bt = Operator('BT', [])
        et = Operator('ET', [])

        self.viewer.on_BT(bt)
        self.viewer.on_BT(bt)
        self.viewer.on_ET(et)
        self.viewer.on_ET(et)

        self.assertEqual(self.viewer.bracket_commands_stack, [])


def quote_pdf(page_content, form_content=b"", font=None):
    if font is None:
        font = b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"
    objects = OrderedDict()
    objects[1] = b"<< /Type /Catalog /Pages 2 0 R >>"
    objects[2] = b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>"
    objects[3] = (
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 100 100] "
        b"/Resources << /Font << /F1 5 0 R >> /XObject << /Fm 6 0 R >> >> "
        b"/Contents 4 0 R >>"
    )
    objects[4] = _stream(page_content)
    objects[5] = font
    objects[6] = _stream(
        form_content,
        prefix=(
            b"/Type /XObject /Subtype /Form /BBox [0 0 100 100] "
            b"/Resources << /Font << /F1 5 0 R >> >>"
        ),
    )
    return _pdf(objects)


class QuoteOperatorsTest(unittest.TestCase):

    def render(self, page_content, form_content=b"", font=None, **kwargs):
        viewer = SimplePDFViewer(
            BytesIO(quote_pdf(page_content, form_content, font)), **kwargs
        )
        viewer.render()
        return viewer

    def test_apostrophe_shows_string(self):
        viewer = self.render(b"BT /F1 12 Tf (one) ' <74776F> ' ET")
        self.assertEqual(viewer.canvas.strings, ["one", "two"])
        self.assertEqual(viewer.canvas.grouped_strings, ["one", "two"])

    def test_double_quote_shows_string_and_sets_spacing(self):
        viewer = self.render(
            b"BT /F1 12 Tf 3 1.5 <7468726565> \" ET"
        )
        self.assertEqual(viewer.canvas.strings, ["three"])
        self.assertEqual(viewer.canvas.grouped_strings, ["three"])
        self.assertEqual(viewer.gss.state.Tw, 3)
        self.assertEqual(float(viewer.gss.state.Tc), 1.5)

    def test_double_quote_mixed_with_other_operators(self):
        viewer = self.render(
            b"BT /F1 12 Tf (a) Tj 2 4 (b) \" (c) ' [(d) -20 (e)] TJ ET"
        )
        self.assertEqual(viewer.canvas.strings, ["a", "b", "c", "d", "e"])
        self.assertEqual(viewer.canvas.grouped_strings, ["a", "b", "c", "de"])
        self.assertEqual((viewer.gss.state.Tw, viewer.gss.state.Tc), (2, 4))

    def test_double_quote_in_form_xobject(self):
        viewer = self.render(
            b"q /Fm Do Q",
            b"BT /F1 12 Tf 1 2 (inform) \" ET",
        )
        self.assertEqual(viewer.canvas.forms["Fm"].strings, ["inform"])

    def test_double_quote_operands_are_rewritten_like_tj(self):
        handler = TextOperatorsMixin()
        handler.canvas = SimpleCanvas()
        handler.decode_string = lambda value: value.decode("ascii")
        handler.gss = type("G", (), {"state": type("S", (), {})()})()
        op = Operator('"', [1, 2, b"x(y"])
        handler.on_quotation(op)
        self.assertEqual(op.args, [1, 2, "(x\\(y)"])

    def test_malformed_double_quote_is_ignored(self):
        viewer = self.render(b"BT /F1 12 Tf (str) \" (ok) Tj ET")
        self.assertEqual(viewer.canvas.strings, ["ok"])

    def test_double_quote_honours_unknown_glyph_policy(self):
        font = (
            b"<< /Type /Font /Subtype /Type0 /BaseFont /F "
            b"/Encoding /Identity-H >>"
        )
        content = b"BT /F1 12 Tf 1 2 <0002> \" ET"
        with self.assertRaises(UnknownGlyphError):
            self.render(content, font=font, unknown_glyph_policy="raise")
        viewer = self.render(
            content, font=font, unknown_glyph_policy="replace",
        )
        self.assertEqual(viewer.canvas.strings, ["\ufffd"])


if __name__ == '__main__':
    unittest.main()
