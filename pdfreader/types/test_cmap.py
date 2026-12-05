import unittest

from .cmap import (
    BFChar, CodespaceRanges, MAX_LISTED_CODES, MappedCodespaceRanges, MapRange,
    Range,
)


class NonHexadecimalCodeTestCase(unittest.TestCase):

    def test_range_does_not_contain_a_non_hexadecimal_code(self):
        self.assertNotIn("ZZ", Range("00", "FF"))

    def test_map_range_raises_key_error(self):
        with self.assertRaises(KeyError):
            MapRange("00", "FF", 0x41)["ZZ"]
        self.assertIsNone(MapRange("00", "FF", 0x41).get("ZZ"))

    def test_mapped_ranges_raise_key_error(self):
        mappings = MappedCodespaceRanges()
        mappings.add(MapRange("00", "FF", 0x41))
        mappings.add(BFChar("0001", "0041"))
        with self.assertRaises(KeyError):
            mappings["ZZ"]
        self.assertIsNone(mappings.get("ZZ"))
        self.assertEqual(mappings["41"], "\x82")


class CodespaceRangesSizeTestCase(unittest.TestCase):

    def test_len_of_a_huge_range_is_arithmetic(self):
        ranges = CodespaceRanges()
        ranges.add(Range("00000000", "FFFFFFFF"))
        self.assertEqual(len(ranges), 2 ** 32)

    def test_len_counts_overlapping_ranges_once(self):
        ranges = CodespaceRanges()
        ranges.add(Range("00", "0F"))
        ranges.add(Range("08", "1F"))
        ranges.add(Range("20", "21"))
        ranges.add(Range("FF", "FF"))
        self.assertEqual(len(ranges), 0x22 + 1)

    def test_len_counts_each_code_length_separately(self):
        ranges = CodespaceRanges()
        ranges.add(Range("00", "01"))
        ranges.add(Range("0000", "0001"))
        self.assertEqual(len(ranges), 4)

    def test_len_matches_as_list(self):
        ranges = CodespaceRanges()
        for begin, end in (("02", "05"), ("04", "09"), ("0100", "01FF"), ("FA", "FF")):
            ranges.add(Range(begin, end))
        self.assertEqual(len(ranges), len(ranges.as_list))

    def test_repeated_ranges_are_listed_once_without_repeating_the_work(self):
        ranges = CodespaceRanges()
        for _ in range(2000):
            ranges.add(Range("0000", "FFFF"))
        self.assertEqual(len(ranges), 65536)
        self.assertEqual(len(ranges.as_list), 65536)

    def test_empty_ranges_have_no_codes(self):
        self.assertEqual(len(CodespaceRanges()), 0)
        self.assertEqual(CodespaceRanges().as_list, [])

    def test_as_list_refuses_a_huge_range_instead_of_exhausting_memory(self):
        ranges = CodespaceRanges()
        ranges.add(Range("00000000", "FFFFFFFF"))
        with self.assertRaises(ValueError):
            ranges.as_list
        self.assertIn("80000000", ranges)

    def test_as_list_accepts_every_two_byte_code(self):
        ranges = CodespaceRanges()
        ranges.add(Range("0000", "FFFF"))
        self.assertEqual(len(ranges.as_list), 65536)
        self.assertLessEqual(65536, MAX_LISTED_CODES)

    def test_as_dict_of_a_huge_range_is_refused(self):
        mappings = MappedCodespaceRanges()
        mappings.add(MapRange("00000000", "FFFFFFFF", 0x41))
        with self.assertRaises(ValueError):
            mappings.as_dict


if __name__ == "__main__":
    unittest.main()
