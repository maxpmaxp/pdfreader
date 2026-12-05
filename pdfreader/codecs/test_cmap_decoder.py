import unittest

from .decoder import CMAPDecoder
from ..types.cmap import BFChar, CMapResource, CodespaceRanges, MappedCodespaceRanges, MapRange, Range
from ..types.native import Name


class CMapDecoderTestCase(unittest.TestCase):

    def decoder(self, mappings, codespaces=None):
        cmap = CMapResource(
            "Test",
            codespace_ranges=codespaces or CodespaceRanges(),
            bf_ranges=mappings,
        )
        return CMAPDecoder({}, resolved=(cmap, None))

    def test_decodes_variable_width_codes(self):
        mappings = MappedCodespaceRanges()
        mappings.add(BFChar("01", "0041"))
        mappings.add(BFChar("0203", "0042"))
        mappings.add(BFChar("040506", "0043"))
        mappings.add(BFChar("0708090A", "0044"))
        codespaces = CodespaceRanges()
        codespaces.add(Range("00", "FF"))
        codespaces.add(Range("0000", "FFFF"))
        codespaces.add(Range("000000", "FFFFFF"))
        codespaces.add(Range("00000000", "FFFFFFFF"))

        result = self.decoder(mappings, codespaces).decode_hexstring(
            "0102030405060708090A"
        )

        self.assertEqual(result, "ABCD")

    def test_missing_mapping_uses_single_byte_fallback(self):
        mappings = MappedCodespaceRanges()
        mappings.add(BFChar("0001", "0041"))

        result = self.decoder(mappings).decode_hexstring("0001420043")

        self.assertEqual(result, "ABC")

    def test_trailing_unmapped_byte_uses_fallback(self):
        mappings = MappedCodespaceRanges()
        mappings.add(BFChar("0001", "0041"))

        result = self.decoder(mappings).decode_hexstring("000142")

        self.assertEqual(result, "AB")

    def test_unmapped_byte_does_not_hide_later_mapping(self):
        mappings = MappedCodespaceRanges()
        mappings.add(BFChar("010203", "0041"))
        mappings.add(BFChar("44", "005A"))

        result = self.decoder(mappings).decode_hexstring("4244")

        self.assertEqual(result, "BZ")

    def test_empty_source_mapping_cannot_stall_decoder(self):
        mappings = MappedCodespaceRanges()
        mappings.add(BFChar("", "0041"))

        result = self.decoder(mappings).decode_hexstring("42")

        self.assertEqual(result, "B")

    def test_reports_incomplete_mapping_at_cmap_code_boundaries(self):
        mappings = MappedCodespaceRanges()
        mappings.add(BFChar("0001", "0041"))
        codespaces = CodespaceRanges()
        codespaces.add(Range("0000", "FFFF"))
        unresolved = []

        result = self.decoder(mappings, codespaces).decode_hexstring(
            "000100020003",
            on_unmapped=lambda code, **unused: unresolved.append(code),
        )

        # the unmapped codes are reported; as legacy text they are glyph
        # indexes with no printable reading and are not leaked as controls
        self.assertEqual(result, "A")
        self.assertEqual(unresolved, [b"\x00\x02", b"\x00\x03"])

    def test_reports_variable_width_codes_without_splitting_bytes(self):
        mappings = MappedCodespaceRanges()
        mappings.add(BFChar("01", "0041"))
        mappings.add(BFChar("0203", "0042"))
        codespaces = CodespaceRanges()
        codespaces.add(Range("00", "7F"))
        codespaces.add(Range("8000", "FFFF"))
        unresolved = []

        self.decoder(mappings, codespaces).decode_hexstring(
            "048005",
            on_unmapped=lambda code, **unused: unresolved.append(code),
        )

        self.assertEqual(unresolved, [b"\x04", b"\x80\x05"])

    def test_replaces_variable_width_codes_without_legacy_fragments(self):
        mappings = MappedCodespaceRanges()
        mappings.add(BFChar("01", "0041"))
        codespaces = CodespaceRanges()
        codespaces.add(Range("00", "7F"))
        codespaces.add(Range("8000", "FFFF"))

        result = self.decoder(mappings, codespaces).decode_hexstring(
            "01800502",
            on_unmapped=lambda code, **unused: {
                b"\x80\x05": "B",
                b"\x02": "C",
            }.get(code),
        )

        self.assertEqual(result, "ABC")

    def test_reliable_to_unicode_mapping_bypasses_resolver(self):
        mappings = MappedCodespaceRanges()
        mappings.add(BFChar("01", "0041"))
        calls = []

        result = self.decoder(mappings).decode_hexstring(
            "01",
            on_unmapped=lambda code, **unused: calls.append(code) or "X",
        )

        self.assertEqual(result, "A")
        self.assertEqual(calls, [])

    def test_longer_reliable_mapping_precedes_short_unmapped_codespace(self):
        mappings = MappedCodespaceRanges()
        mappings.add(BFChar("0102", "0041"))
        codespaces = CodespaceRanges()
        codespaces.add(Range("00", "7F"))
        codespaces.add(Range("0000", "FFFF"))
        calls = []

        result = self.decoder(mappings, codespaces).decode_hexstring(
            "0102",
            on_unmapped=lambda code, **unused: calls.append(code) or "X",
        )

        self.assertEqual(result, "A")
        self.assertEqual(calls, [])

    def test_predefined_cmap_reports_reliable_cid_not_unicode(self):
        reports = []
        decoder = CMAPDecoder(dict(Encoding=Name("Identity-H")))

        result = decoder.decode_hexstring(
            "0001",
            on_unmapped=lambda code, **values: reports.append(
                (code, values["cid"])
            ),
        )

        self.assertEqual(result, "")
        self.assertEqual(reports, [(b"\x00\x01", 1)])

    def test_unmapped_multi_byte_code_is_consumed_whole(self):
        mappings = MappedCodespaceRanges()
        mappings.add(BFChar("8001", "0058"))
        codespaces = CodespaceRanges()
        codespaces.add(Range("0000", "FFFF"))

        # 8041 has no mapping and no Latin-1 reading: it must not leak
        # its bytes ("\x80A") into the text or shift the next code
        result = self.decoder(mappings, codespaces).decode_hexstring("80418001")

        self.assertEqual(result, "X")

    def test_unmapped_code_keeps_alignment_with_variable_width_codespace(self):
        mappings = MappedCodespaceRanges()
        mappings.add(BFChar("01", "0041"))
        mappings.add(BFChar("8002", "0042"))
        codespaces = CodespaceRanges()
        codespaces.add(Range("00", "7F"))
        codespaces.add(Range("8000", "FFFF"))

        result = self.decoder(mappings, codespaces).decode_hexstring("01" "8199" "8002" "01")

        self.assertEqual(result, "ABA")

    def test_unmapped_code_with_leading_zero_byte_is_still_read_as_latin1(self):
        mappings = MappedCodespaceRanges()
        mappings.add(BFChar("0001", "0041"))
        codespaces = CodespaceRanges()
        codespaces.add(Range("0000", "FFFF"))

        result = self.decoder(mappings, codespaces).decode_hexstring("000100420001")

        self.assertEqual(result, "ABA")


    def test_unmapped_code_does_not_misalign_codes_without_codespace(self):
        # 0041 is unmapped; the bytes 00 41 00 01 41 00 must stay two-byte
        # codes. Reading them one byte at a time found the mapped code 4100
        # across the boundary of 0041 and 0001.
        mappings = MappedCodespaceRanges()
        mappings.add(BFChar("0001", "0061"))
        mappings.add(BFChar("4100", "0062"))

        result = self.decoder(mappings).decode_hexstring("004100014100")

        self.assertEqual(result, "Aab")

    def test_unmapped_control_code_is_dropped_and_keeps_alignment(self):
        mappings = MappedCodespaceRanges()
        mappings.add(BFChar("0002", "0061"))
        mappings.add(BFChar("4100", "0062"))

        result = self.decoder(mappings).decode_hexstring("000100024100")

        self.assertEqual(result, "ab")

    def test_unmapped_code_policies_see_the_same_codes(self):
        mappings = MappedCodespaceRanges()
        mappings.add(BFChar("0001", "0061"))
        mappings.add(BFChar("4100", "0062"))
        seen = []

        result = self.decoder(mappings).decode_hexstring(
            "004100014100",
            on_unmapped=lambda code, **unused: seen.append(code) or "?",
        )

        self.assertEqual(result, "?ab")
        self.assertEqual(seen, [b"\x00A"])


class MappedCodespaceRangesIndexTestCase(unittest.TestCase):

    def test_preserves_first_match_for_overlapping_ranges(self):
        mappings = MappedCodespaceRanges()
        mappings.add(MapRange("00", "0F", "0041"))
        mappings.add(BFChar("05", "005A"))

        self.assertEqual(mappings["05"], "F")

    def test_merge_invalidates_lookup_index(self):
        mappings = MappedCodespaceRanges()
        mappings.add(BFChar("01", "0041"))
        self.assertEqual(mappings["01"], "A")
        additional = MappedCodespaceRanges()
        additional.add(BFChar("02", "0042"))

        mappings.merge(additional)

        self.assertEqual(mappings["02"], "B")
        self.assertEqual(mappings.code_lengths, [2])


if __name__ == "__main__":
    unittest.main()
