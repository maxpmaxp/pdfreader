import unittest
from io import BytesIO

from .cmap import CMapParser, CMapParserException


class CMapLinearParserTestCase(unittest.TestCase):

    def parse(self, body):
        source = b"".join([
            b"/CIDInit /ProcSet findresource begin\n",
            b"12 dict begin\n",
            b"begincmap\n",
            body,
            b"endcmap\n",
            b"CMapName currentdict /CMap defineresource pop\n",
            b"end end\n",
        ])
        return CMapParser(BytesIO(source)).cmap()

    def test_parses_interleaved_sections_in_one_forward_order(self):
        cmap = self.parse(b"""
/CMapName /MixedWidths def
1 begincodespacerange
<00> <FF>
endcodespacerange
1 beginbfchar
<20> <0020>
endbfchar
1 begincodespacerange
<0000> <FFFF>
endcodespacerange
1 beginbfrange
<0100> <0102> <0041>
endbfrange
""")

        self.assertEqual(cmap.name, "MixedWidths")
        self.assertEqual(len(cmap.codespace_ranges.ranges), 2)
        self.assertEqual(cmap.bf_ranges["20"], " ")
        self.assertEqual(cmap.bf_ranges["0100"], "A")
        self.assertEqual(cmap.bf_ranges["0102"], "C")

    def test_tolerates_incorrect_section_counts(self):
        cmap = self.parse(b"""
/CMapName /BadCount def
99 beginbfchar
<01> <0041>
endbfchar
0 beginbfrange
<02> <03> <0042>
endbfrange
""")

        self.assertEqual(cmap.bf_ranges["01"], "A")
        self.assertEqual(cmap.bf_ranges["02"], "B")
        self.assertEqual(cmap.bf_ranges["03"], "C")

    def test_preserves_range_precedence_for_overlapping_char(self):
        cmap = self.parse(b"""
/CMapName /Overlap def
1 beginbfchar
<05> <005A>
endbfchar
1 beginbfrange
<00> <0F> <0041>
endbfrange
""")

        self.assertEqual(cmap.bf_ranges["05"], "F")

    def test_tolerates_missing_endcmap(self):
        source = b"".join([
            b"/CIDInit /ProcSet findresource begin\n",
            b"12 dict begin\n",
            b"begincmap\n",
            b"1 beginbfchar\n<01> <0041>\nendbfchar\n",
        ])

        cmap = CMapParser(BytesIO(source)).cmap()

        self.assertEqual(cmap.bf_ranges["01"], "A")


class CMapParserCompatibilityTestCase(unittest.TestCase):

    def test_cmap_name_scans_to_first_name(self):
        parser = CMapParser(BytesIO(b"/Other /Value def /CMapName /Found"))

        self.assertEqual(parser.cmap_name(), "Found")

    def test_skip_until_token_leaves_parser_at_token(self):
        parser = CMapParser(BytesIO(b"one two target"))

        self.assertTrue(parser.skip_until_token("target"))
        self.assertEqual(parser.expected_token("target"), "target")
        self.assertFalse(parser.skip_until_token("missing"))

    def test_public_section_parsers_remain_available(self):
        codespace = CMapParser(
            BytesIO(b"begincodespacerange <00> <FF> endcodespacerange")
        ).codespacerange()
        ranges = CMapParser(
            BytesIO(b"beginbfrange <00> <01> <0041> endbfrange")
        ).mapped_codespacerange("bf")
        chars = CMapParser(
            BytesIO(b"begincidchar <02> <0003> endcidchar")
        ).mapped_char("cid")

        self.assertIn("7F", codespace)
        self.assertEqual(ranges["01"], "B")
        self.assertEqual(chars["02"], chr(3))

    def test_rejects_invalid_range_target(self):
        parser = CMapParser(
            BytesIO(b"beginbfrange <00> <01> /Invalid endbfrange")
        )

        with self.assertRaises(CMapParserException):
            parser.mapped_codespacerange("bf")


if __name__ == "__main__":
    unittest.main()
