from collections import OrderedDict
from io import BytesIO
import unittest

from .simple import SimplePDFViewer
from .test_glyph_diagnostics import _pdf, _stream
from ..codecs.decoder import DecoderCache
from ..codecs.glyphs import GlyphDiagnostics, GlyphInfo


_CMAP = b"""/CIDInit /ProcSet findresource begin
12 dict begin
begincmap
/CMapName /Incomplete def
1 begincodespacerange
<00> <FF>
endcodespacerange
1 beginbfchar
<01> <0041>
endbfchar
endcmap
end end
"""

_TOUNICODE_FONT = (
    b"<< /Type /Font /Subtype /Type0 /BaseFont /A "
    b"/Encoding /Identity-H /ToUnicode 6 0 R >>"
)
_BARE_FONT = b"<< /Type /Font /Subtype /Type1 /BaseFont /Foo >>"


def _document(font, content):
    objects = OrderedDict()
    objects[1] = b"<< /Type /Catalog /Pages 2 0 R >>"
    objects[2] = b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>"
    objects[3] = (
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 100 100] "
        b"/Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>"
    )
    objects[4] = _stream(content)
    objects[5] = font
    objects[6] = _stream(_CMAP)
    return _pdf(objects)


def _strings(font, content, **options):
    viewer = SimplePDFViewer(BytesIO(_document(font, content)), **options)
    viewer.render()
    return viewer.canvas.strings


class PolicyAppliesPerCodeTests(unittest.TestCase):
    """Policies touch only unresolved codes, never resolvable neighbours."""

    CONTENT = b"BT /F1 12 Tf <010201> Tj ET"

    def test_replace_keeps_codes_the_tounicode_map_resolves(self):
        self.assertEqual(
            _strings(_TOUNICODE_FONT, self.CONTENT,
                     unknown_glyph_policy="replace"),
            ["A�A"],
        )

    def test_escape_keeps_codes_the_tounicode_map_resolves(self):
        self.assertEqual(
            _strings(_TOUNICODE_FONT, self.CONTENT,
                     unknown_glyph_policy="escape"),
            ["A\\x02A"],
        )

    def test_resolver_sees_only_the_unresolved_code(self):
        seen = []

        def resolver(info):
            seen.append(info.code_hex)
            return "?"

        self.assertEqual(
            _strings(_TOUNICODE_FONT, self.CONTENT, glyph_resolver=resolver),
            ["A?A"],
        )
        self.assertEqual(seen, ["02"])

    def test_font_without_any_reliable_mapping_is_unresolved_as_a_whole(self):
        # By design: with no /Encoding and no ToUnicode the latin-1 guess is
        # not a reliable mapping, so every code of the font is unresolved.
        self.assertEqual(
            _strings(_BARE_FONT, self.CONTENT,
                     unknown_glyph_policy="replace"),
            ["���"],
        )
        self.assertEqual(
            _strings(_BARE_FONT, self.CONTENT),
            ["\x01\x02\x01"],
        )


class GlyphDiagnosticsLimitTests(unittest.TestCase):

    def info(self, code):
        return GlyphInfo("object:1:0", bytes(bytearray((code,))))

    def test_default_is_unbounded(self):
        diagnostics = GlyphDiagnostics(enabled=True)
        for code in range(200):
            diagnostics.record(self.info(code))
        self.assertEqual(len(diagnostics), 200)
        self.assertEqual(diagnostics.overflow, 0)
        self.assertIsNone(diagnostics.max_entries)

    def test_cap_counts_new_codes_as_overflow_but_keeps_counting_known(self):
        diagnostics = GlyphDiagnostics(enabled=True, max_entries=2)
        diagnostics.record(self.info(1))
        diagnostics.record(self.info(2))
        self.assertIsNone(diagnostics.record(self.info(3)))
        self.assertIsNone(diagnostics.record(self.info(4)))
        self.assertEqual(diagnostics.record(self.info(1)).count, 2)

        self.assertEqual(len(diagnostics), 2)
        self.assertEqual(diagnostics.overflow, 2)

        diagnostics.clear()
        self.assertEqual(len(diagnostics), 0)
        self.assertEqual(diagnostics.overflow, 0)

    def test_negative_cap_is_rejected(self):
        with self.assertRaises(ValueError):
            GlyphDiagnostics(max_entries=-1)

    def test_viewer_diagnostics_cap_can_be_set_after_construction(self):
        viewer = SimplePDFViewer(
            BytesIO(_document(
                _TOUNICODE_FONT, b"BT /F1 12 Tf <020304> Tj ET"
            )),
            collect_glyph_diagnostics=True,
        )
        viewer.glyph_diagnostics.max_entries = 1
        viewer.render()
        self.assertEqual(len(viewer.glyph_diagnostics), 1)
        self.assertEqual(viewer.glyph_diagnostics.overflow, 2)
        self.assertEqual(viewer.canvas.strings, ["\x02\x03\x04"])


class DirectFontKeyMemoTests(unittest.TestCase):

    def test_direct_font_key_is_computed_once_per_font_object(self):
        from ..codecs import decoder as decoder_module
        calls = []
        original = decoder_module.font_key

        def counting(font, reference=None):
            calls.append(1)
            return original(font, reference=reference)

        decoder_module.font_key = counting
        try:
            cache = DecoderCache()
            font = {"Subtype": "Type1", "BaseFont": "Foo"}
            first = cache.glyph_info(font, b"\x01")
            second = cache.glyph_info(font, b"\x02")
            other = cache.glyph_info(dict(font), b"\x01")
        finally:
            decoder_module.font_key = original

        self.assertEqual(len(calls), 2)
        self.assertEqual(first.font_key, second.font_key)
        self.assertEqual(first.font_key, other.font_key)


if __name__ == "__main__":
    unittest.main()
