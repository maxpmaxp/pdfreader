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

    def test_missing_endstream_uses_the_declared_length(self):
        parser = BasicTypesParser(b'stream\nabcdefghijklmnopqrst')

        with self.assertLogs('pdfreader.parsers.base', 'WARNING'):
            stream = parser._stream({'Length': 1})

        self.assertEqual(b'a', stream.stream)
        self.assertEqual(b'b', parser.current)
        self.assertEqual(1, parser.boundary_scan_stats['endstream_fallbacks'])

    def test_unrecoverable_missing_endstream_restores_the_error_position(self):
        class Limited(BasicTypesParser):
            def _endstream_scan_limit(self):
                return 10

        parser = Limited(b'stream\nabcdefghijklmnopqrst')

        with self.assertRaisesRegex(ParserException, 'endstream expected'):
            parser._stream({})

        self.assertEqual(b'a', parser.current)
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

    def test_glued_ei_does_not_swallow_following_inline_image(self):
        source = (
            b'q BI /W 1 /H 1 /BPC 8 /CS /G ID \x01payloadEI Q\n'
            b'BT (hello) Tj ET\n'
            b'q BI /W 1 /H 1 /BPC 8 /CS /G ID \x02abc EI Q\n'
        )
        parser = self.parser(source[2:], 9)

        first = parser.inline_image()

        self.assertEqual(b'\x01payload', first.data)
        self.assertEqual(
            1, parser.boundary_scan_stats['inline_image_fallbacks'])
        parser.maybe_spaces_or_comments()
        self.assertEqual('Q', parser.object())

    def test_glued_ei_followed_by_text_object_keeps_loose_candidate(self):
        parser = self.parser(
            b'BI /W 1 /H 1 ID \x01payloadEI Q BT (x) Tj ET Q x EI Q', 9
        )

        self.assertEqual(b'\x01payload', parser.inline_image().data)

    def test_binary_span_without_structure_still_prefers_strict_marker(self):
        parser = self.parser(
            b'BI /W 1 /H 1 ID aEI Q BTX \x80 ETA BIX IDX x\nEI Q', 5
        )

        self.assertEqual(
            b'aEI Q BTX \x80 ETA BIX IDX x', parser.inline_image().data)

    def test_dictionary_length_selects_matching_candidate(self):
        # 2x2 8-bit gray = 4 bytes, so the glued EI at offset 4 is the end
        # even though a plausible strict EI follows without any structure.
        tail = b'ID abcdEI Q x\nEI Q'
        parser = self.parser(b'BI /W 2 /H 2 /BPC 8 /CS /G ' + tail, 4)
        self.assertEqual(b'abcd', parser.inline_image().data)
        self.assertEqual(
            1, parser.boundary_scan_stats['inline_image_fallbacks'])

        # without a computable length the strict marker wins (see above)
        parser = self.parser(b'BI /W 2 /H 2 ' + tail, 4)
        self.assertEqual(b'abcdEI Q x', parser.inline_image().data)

    def test_dictionary_length_ignored_for_filtered_images(self):
        parser = self.parser(
            b'BI /W 2 /H 2 /BPC 8 /CS /G /F /AHx ID 00 EI Q', 4)

        self.assertEqual(b'00', parser.inline_image().data)

    def test_expected_data_length(self):
        calc = InlineImageParser._expected_data_length
        self.assertEqual(
            6, calc({'W': 3, 'H': 2, 'BPC': 8, 'CS': 'G'}))
        self.assertEqual(
            18, calc({'W': 3, 'H': 2, 'BPC': 8, 'CS': 'DeviceRGB'}))
        self.assertEqual(4, calc({'W': 9, 'H': 2, 'IM': True}))
        self.assertEqual(
            2, calc({'W': 2, 'H': 2, 'BPC': 4, 'CS': ['I', 'RGB', 1, '00']}))
        self.assertIsNone(calc({'W': 3, 'H': 2, 'BPC': 8, 'CS': 'G',
                                'F': 'Fl'}))
        self.assertIsNone(calc({'W': 3, 'H': 2, 'BPC': 8, 'CS': 'Cs1'}))
        self.assertIsNone(calc({'W': 3, 'H': 2}))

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
