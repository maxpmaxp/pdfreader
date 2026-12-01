import unittest

from .base import BasicTypesParser
from ..exceptions import ParserException


class TestBasicTypesParser(unittest.TestCase):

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


if __name__ == '__main__':
    unittest.main()
