import unittest

from .base import BasicTypesParser
from .document import RegistryPDFParser
from ..buffer import Buffer
from ..exceptions import ParserException


class TestBasicTypesParser(unittest.TestCase):

    def test_unterminated_string_raises_parser_exception(self):
        for source in (b'(abc', b'(abc(def)', b'(abc\\', b'(', b'(a\\0'):
            with self.assertRaises(ParserException) as caught:
                BasicTypesParser(source, 0).string()
            self.assertTrue(caught.exception.recovery_action)

    def string(self, source):
        return BasicTypesParser(source, 0).string()

    def test_unknown_escape_drops_the_reverse_solidus(self):
        self.assertEqual(self.string(b'(a\\qb \\8 \\9 \\z)'), b'aqb 8 9 z')

    def test_octal_overflow_is_ignored(self):
        self.assertEqual(self.string(b'(\\400|\\401|\\777|\\377)'), b'\x00|\x01|\xff|\xff')
        self.assertEqual(self.string(b'(\\4000)'), b'\x000')

    def test_raw_line_breaks_read_as_line_feed(self):
        self.assertEqual(self.string(b'(a\rb\r\nc\nd\n\re)'), b'a\nb\nc\nd\n\ne')

    def test_escaped_line_breaks_are_still_continuations(self):
        self.assertEqual(self.string(b'(a\\\r\nb\\\rc\\\nd)'), b'abcd')

    def test_comment_may_end_at_eof(self):
        parser = BasicTypesParser(b'%comment without trailing newline', 0)

        self.assertEqual(parser.comment(),
                         '%comment without trailing newline')
        self.assertTrue(parser.is_eof)
        self.assertFalse(parser.is_eol)

    def test_eol_rejects_eof(self):
        for source in (b'', b'x'):
            parser = BasicTypesParser(source, 0)
            if source:
                parser.next()

            self.assertTrue(parser.is_eof)
            self.assertFalse(parser.is_eol)
            with self.assertRaises(ParserException):
                parser.eol()


class TestRegistryPDFParserBufferSearch(unittest.TestCase):

    def parser(self, source):
        parser = RegistryPDFParser.__new__(RegistryPDFParser)
        parser.buffer = Buffer(source, 0, 3)
        return parser

    def test_skip_until_next_indirect_object_crosses_blocks(self):
        parser = self.parser(b'payload endobj\n% comment\n42 0 obj')

        parser.skip_until_next_indirect_object()

        self.assertEqual(parser.current, b'4')

    def test_skip_until_next_indirect_object_rejects_missing_marker(self):
        parser = self.parser(b'payload without a marker')

        with self.assertRaises(ParserException):
            parser.skip_until_next_indirect_object()


if __name__ == '__main__':
    unittest.main()
