import unittest

from .glyphs import (
    GlyphDiagnostics, GlyphInfo, UnknownGlyphError, escaped_glyph_code,
    font_key, normalize_unknown_glyph_policy,
)
from ..types.native import IndirectReference


class GlyphInfoTests(unittest.TestCase):

    def test_exposes_original_bytes_and_uppercase_hex(self):
        info = GlyphInfo("object:7:0", b"\x00\xaf")

        self.assertEqual(info.raw_code, b"\x00\xaf")
        self.assertEqual(info.code_hex, "00AF")

    def test_rejects_text_in_place_of_raw_bytes(self):
        with self.assertRaisesRegex(TypeError, "raw_code must be bytes"):
            GlyphInfo("font", "01")

    def test_is_immutable(self):
        info = GlyphInfo("font", b"\x01")

        with self.assertRaises(AttributeError):
            info.font_key = "other"


class GlyphDiagnosticsTests(unittest.TestCase):

    def test_disabled_collection_does_not_retain_records(self):
        diagnostics = GlyphDiagnostics()

        diagnostics.record(GlyphInfo("font", b"\x01"))

        self.assertEqual(len(diagnostics), 0)

    def test_deduplicates_occurrences_and_bounds_context(self):
        diagnostics = GlyphDiagnostics(enabled=True, context_limit=2)
        for page_number in (1, 2, 3, 3):
            diagnostics.record(GlyphInfo(
                "font",
                b"\x01",
                resource_name="F{}".format(page_number),
                page_number=page_number,
            ))

        diagnostic = next(iter(diagnostics))
        self.assertEqual(diagnostic.count, 4)
        self.assertEqual(diagnostic.resource_names, ("F1", "F2"))
        self.assertEqual(diagnostic.page_numbers, (1, 2))
        self.assertTrue(diagnostic.contexts_truncated)

    def test_same_code_in_different_fonts_remains_distinct(self):
        diagnostics = GlyphDiagnostics(enabled=True)

        diagnostics.record(GlyphInfo("font-one", b"\x01"))
        diagnostics.record(GlyphInfo("font-two", b"\x01"))

        self.assertEqual(
            [item.font_key for item in diagnostics],
            ["font-one", "font-two"],
        )


class UnknownGlyphPolicyTests(unittest.TestCase):

    def test_validates_policy_names(self):
        self.assertEqual(normalize_unknown_glyph_policy(None), "legacy")
        self.assertEqual(normalize_unknown_glyph_policy("escape"), "escape")
        with self.assertRaises(ValueError):
            normalize_unknown_glyph_policy("guess")

    def test_escapes_every_source_byte(self):
        self.assertEqual(escaped_glyph_code(b"\x80\x05"), "\\x80\\x05")

    def test_error_exposes_structured_glyph(self):
        glyph = GlyphInfo("font", b"\x02")

        error = UnknownGlyphError(glyph)

        self.assertIs(error.glyph, glyph)
        self.assertIn("02", str(error))


class FontKeyTests(unittest.TestCase):

    def test_indirect_reference_is_stable_and_readable(self):
        self.assertEqual(
            font_key({}, reference=IndirectReference(12, 3)),
            "object:12:3",
        )

    def test_equivalent_direct_fonts_have_stable_content_key(self):
        first = {"Subtype": "Type1", "BaseFont": "Example"}
        second = {"BaseFont": "Example", "Subtype": "Type1"}

        self.assertEqual(font_key(first), font_key(second))
        self.assertTrue(font_key(first).startswith("direct:"))

    def test_different_direct_fonts_do_not_share_a_key(self):
        first = {"Subtype": "Type1", "BaseFont": "First"}
        second = {"Subtype": "Type1", "BaseFont": "Second"}

        self.assertNotEqual(font_key(first), font_key(second))


if __name__ == "__main__":
    unittest.main()
