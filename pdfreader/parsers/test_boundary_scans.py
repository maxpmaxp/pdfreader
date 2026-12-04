import unittest

from ..buffer import Buffer
from ..exceptions import ParserException
from .base import BasicTypesParser
from .document import PDFParser, RegistryPDFParser
from .inlineimage import InlineImageParser


class DocumentBoundaryScanTest(unittest.TestCase):

    def test_xref_offset_uses_last_incremental_marker_across_blocks(self):
        source = (
            b'%PDF-1.7\nstartxref\n11\n%%EOF\n'
            b'incremental update\nstartxref\n29\n%%EOF\n'
        )
        parser = PDFParser(Buffer(source, 0, 4))

        self.assertEqual(29, parser.xref_offset())

    def test_eof_search_remains_limited_to_last_1024_bytes(self):
        parser = PDFParser(b'%PDF-1.7\n%%EOF\n' + b' ' * 1020)

        with self.assertRaisesRegex(ParserException, '%%EOF not found'):
            parser.seek_eof()

    def test_backwards_endobj_search_crosses_blocks(self):
        parser = RegistryPDFParser.__new__(RegistryPDFParser)
        parser.buffer = Buffer(b'1 0 obj null endobj\n2 0 obj null endobj\nxref', -1, 5)

        parser.skip_backwards_until(b'endobj')

        self.assertEqual(b'endobj', parser.read(6))


class StreamBoundaryScanTest(unittest.TestCase):

    def test_wrong_length_fallback_bulk_reads_split_endstream(self):
        payload = b'x' * 4097
        parser = BasicTypesParser(
            Buffer(b'stream\n' + payload + b'\r\nendstream', 0, 7)
        )

        stream = parser._stream({'Length': 1})

        self.assertEqual(payload, stream.stream)
        self.assertEqual(1, parser.boundary_scan_stats['endstream_fallbacks'])
        self.assertLessEqual(len(parser.buffer.data), parser.buffer.block_size)

    def test_missing_endstream_restores_the_error_position(self):
        parser = BasicTypesParser(b'stream\nabcdefghijklmnopqrst')

        with self.assertRaisesRegex(ParserException, 'endstream expected'):
            parser._stream({'Length': 1})

        self.assertEqual(b'k', parser.current)
        self.assertEqual(1, parser.boundary_scan_stats['endstream_fallbacks'])


class InlineImageBoundaryScanTest(unittest.TestCase):

    def parser(self, source, block_size=5):
        return InlineImageParser(Buffer(source, 0, block_size))

    def test_rejects_false_ei_marker_inside_binary_data(self):
        payload = (
            b'binary EI\x01one EI \x00two EI xx\x01three EI '
            + b'x' * 33 + b'\x01tail'
        )
        source = b'BI /W 1 /H 1 ID ' + payload + b' EI Q'
        parser = self.parser(source, 4)

        image = parser.inline_image()

        self.assertEqual(payload, image.data)
        self.assertEqual(
            4,
            parser.boundary_scan_stats['inline_image_candidates_rejected'],
        )
        self.assertNotIn('inline_image_fallbacks', parser.boundary_scan_stats)

    def test_delimiter_after_ei_is_valid_content(self):
        parser = self.parser(b'BI /W 1 /H 1 ID payload EI /Name Do', 4)

        image = parser.inline_image()

        self.assertEqual(b'payload', image.data)

    def test_legacy_malformed_delimiter_uses_measured_fallback(self):
        parser = self.parser(b'BI /W 1 /H 1 ID payloadEI Q', 3)

        image = parser.inline_image()

        self.assertEqual(b'payload', image.data)
        self.assertEqual(1, parser.boundary_scan_stats['inline_image_fallbacks'])

    def test_strict_marker_wins_over_earlier_malformed_delimiter(self):
        parser = self.parser(
            b'BI /W 4 /H 4 /BPC 8 /CS /G ID '
            b'\x01\x02\x03AEI Q ok\x80\x81\x82tail\nEI Q', 3
        )

        image = parser.inline_image()

        self.assertEqual(b'\x01\x02\x03AEI Q ok\x80\x81\x82tail', image.data)
        self.assertEqual(b' ', parser.current)
        self.assertNotIn('inline_image_fallbacks', parser.boundary_scan_stats)

    def test_malformed_delimiter_is_used_only_without_strict_marker(self):
        parser = self.parser(
            b'BI /W 1 /H 1 ID \x01\x02AEI Q ok\x80tail', 3
        )

        image = parser.inline_image()

        self.assertEqual(b'\x01\x02A', image.data)
        self.assertEqual(b'Q', parser.current)
        self.assertEqual(1, parser.boundary_scan_stats['inline_image_fallbacks'])

    def test_first_strict_marker_needs_no_fallback(self):
        parser = self.parser(b'BI /W 1 /H 1 ID payload EI Q x EI Q', 3)

        image = parser.inline_image()

        self.assertEqual(b'payload', image.data)
        self.assertEqual({}, parser.boundary_scan_stats)

    def test_fallback_at_offset_zero_does_not_mask_strict_marker(self):
        parser = self.parser(b'EI Q more EI Q', 4)

        self.assertEqual((10, False), parser._find_inline_image_end(0))

        parser = self.parser(b'EI Q', 4)

        self.assertEqual((0, True), parser._find_inline_image_end(0))

    def test_binary_ei_next_to_whitespace_is_not_a_terminator(self):
        payload = b'\x00EI\x00 \x01 EI\x80\x02EI \xff\xfe\n\x03'
        parser = self.parser(
            b'BI /W 1 /H 1 ID ' + payload + b'\nEI Q', 4
        )

        image = parser.inline_image()

        self.assertEqual(payload, image.data)
        self.assertNotIn('inline_image_fallbacks', parser.boundary_scan_stats)

    def test_comment_after_ei_is_valid_content(self):
        parser = self.parser(
            b'BI /W 1 /H 1 ID payload EI % comment\nQ', 4
        )

        image = parser.inline_image()

        self.assertEqual(b'payload', image.data)
        self.assertEqual({}, parser.boundary_scan_stats)

    def test_missing_ei_raises_parser_exception(self):
        parser = self.parser(b'BI /W 1 /H 1 ID payload', 4)

        with self.assertRaisesRegex(ParserException, 'EI expected'):
            parser.inline_image()


if __name__ == '__main__':
    unittest.main()
