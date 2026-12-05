import io
import unittest
from decimal import Decimal

from ..buffer import Buffer
from ..constants import DELIMITERS, EOL, WHITESPACES
from ..exceptions import ParserException
from ..types.native import Comment
from .base import BasicTypesParser
from .content import ContentParser

BLOCK_SIZES = (1, 2, 3, 4, 5, 7, 16, 1024)


def parser(data, block_size, offset=0, cls=BasicTypesParser):
    return cls(Buffer(io.BytesIO(data), offset, block_size), 0)


def outcome(call):
    try:
        return 'ok', call()
    except ParserException as error:
        return 'error', str(error)


class WindowIndependenceTest(unittest.TestCase):
    """Tokenizer results never depend on where the buffer window ends."""

    def results(self, data, method, offset=0):
        """Result of ``method`` for every block size, positions included."""
        found = set()
        for block_size in BLOCK_SIZES:
            p = parser(data, block_size, offset)
            result = outcome(getattr(p, method))
            found.add((result, p.buffer.position))
        return found

    def assert_window_independent(self, data, method, expected_result, expected_position, offset=0):
        found = self.results(data, method, offset)
        self.assertEqual({(expected_result, expected_position)}, found, (method, data))

    def test_numbers(self):
        cases = [
            (b'123 ', 123, 3), (b'-12', -12, 3), (b'+5x', 5, 2), (b'.5', Decimal('0.5'), 2),
            (b'-.25 ', Decimal('-0.25'), 4), (b'12.50]', Decimal('12.50'), 5), (b'7.', Decimal('7.0'), 2),
            (b'0012', 12, 4), (b'1' * 40, int('1' * 40), 40),
        ]
        for data, value, position in cases:
            self.assert_window_independent(data, 'numeric', ('ok', value), position)
        for data in (b'', b'-', b'+.', b'x1', b'.x'):
            found = self.results(data, 'numeric')
            self.assertEqual(1, len(found), data)
            self.assertEqual('error', found.pop()[0][0])

    def test_names(self):
        cases = [
            (b'/Name ', 'Name', 5), (b'/A#20B/', 'A B', 6), (b'/N#', 'N#', 3), (b'/#4', '#4', 3),
            (b'/#41#42', 'AB', 7), (b'/', '', 1), (b'/a.b-c_d[', 'a.b-c_d', 8), (b'/#4G', '#4G', 4),
            (b'/' + b'x' * 50 + b'#7e)', 'x' * 50 + '~', 54),
        ]
        for data, value, position in cases:
            self.assert_window_independent(data, 'name', ('ok', value), position)

    def test_tokens(self):
        cases = [(b'T* ', 'T*', 2), (b"'(", "'", 1), (b'ab#cd/', 'ab#cd', 5), (b'x' * 70, 'x' * 70, 70),
                 (b'\xff\x80 ', '\xff\x80', 2)]
        for data, value, position in cases:
            self.assert_window_independent(data, 'token', ('ok', value), position)
        for data in (b'1a', b'(', b' x', b''):
            self.assertEqual(1, len(self.results(data, 'token')), data)

    def test_literal_strings(self):
        cases = [
            (b'(abc)', b'abc', 5), (b'(a(b)c)x', b'a(b)c', 7), (b'(\\101\\60\\7)', b'A0\x07', 11),
            (b'(a\\\nb)', b'ab', 6), (b'(a\\\r\nb)', b'ab', 7), (b'(a\rb)', b'a\nb', 5),
            (b'(a\r\nb)', b'a\nb', 6), (b'(a\nb)', b'a\nb', 5), (b'(\\q\\(\\))', b'q()', 8),
            (b'(' + b'z' * 80 + b')', b'z' * 80, 82), (b'()', b'', 2), (b'(\xff\x00)', b'\xff\x00', 4),
        ]
        for data, value, position in cases:
            self.assert_window_independent(data, 'string', ('ok', value), position)
        for data in (b'(abc', b'(a\\', b'(', b'(a(b)'):
            found = self.results(data, 'string')
            self.assertEqual(1, len(found), data)
            self.assertEqual(('error', 'Unterminated string'), found.pop()[0])

    def test_hex_strings(self):
        cases = [
            (b'<01020a0B>', '01020A0B', 10), (b'<0>', '00', 3), (b'<01 AA\nFF 1>', '01AAFF10', 12),
            (b'<>', '', 2), (b'<a%c\nb>', 'AB', 7), (b'<' + b'ab' * 30 + b'>', 'AB' * 30, 62),
        ]
        for data, value, position in cases:
            self.assert_window_independent(data, 'hexstring', ('ok', value), position)
        self.assertEqual(1, len(self.results(b'<0011XX>', 'hexstring')))

    def test_comments(self):
        cases = [
            (b'%abc\n', '%abc', 5), (b'%abc\r\nx', '%abc', 6), (b'%abc\rx', '%abc', 5), (b'%', '%', 1),
            (b'%\n', '%', 2), (b'%no end', '%no end', 7), (b'%' + b'c' * 60 + b'\n\n', '%' + 'c' * 60, 62),
            (b'%a\n\rb', '%a', 3), (b'%\xff\xfe\n', '%\xff\xfe', 4),
        ]
        for data, value, position in cases:
            self.assert_window_independent(data, 'comment', ('ok', Comment(value)), position)

    def test_spaces_and_comments(self):
        data = b' \t\x00\x0c\r\n % one\n%two\r\n   (x)'
        self.assert_window_independent(
            data, 'maybe_spaces_or_comments', ('ok', Comment('% one\n%two')), data.index(b'('))
        data = b'  \n\n  x'
        self.assert_window_independent(data, 'maybe_spaces_or_comments', ('ok', ''), 6)
        self.assert_window_independent(b' ' * 100, 'maybe_spaces_or_comments', ('ok', ''), 100)
        self.assert_window_independent(b' ' * 100 + b'%', 'maybe_spaces_or_comments',
                                       ('ok', Comment('%')), 101)

    def test_scanning_after_stepping_backward(self):
        data = b'abc def (str) 12'
        for block_size in BLOCK_SIZES:
            p = parser(data, block_size, 8)
            for _ in range(4):
                p.prev()
            self.assertEqual('def', p.token(), block_size)
            p.maybe_spaces()
            self.assertEqual(b'str', p.string(), block_size)
            p.maybe_spaces()
            self.assertEqual(12, p.numeric(), block_size)
            self.assertTrue(p.is_eof)

    def test_scanning_at_the_end_of_input(self):
        for block_size in BLOCK_SIZES:
            p = parser(b'abc', block_size)
            self.assertEqual('abc', p.token())
            self.assertTrue(p.is_eof)
            self.assertEqual(3, p.buffer.position)
            p.maybe_spaces()
            self.assertEqual(3, p.buffer.position)
            self.assertEqual('', p.maybe_spaces_or_comments())
            self.assertIsNone(p.current)


class ByteClassTest(unittest.TestCase):
    """Every byte value is classified as the character constants say."""

    def test_predicates(self):
        for value in range(256):
            byte = bytes([value])
            p = parser(byte, 1)
            self.assertEqual(byte in WHITESPACES, p.is_whitespace, value)
            self.assertEqual(byte in DELIMITERS, p.is_delimiter, value)
            self.assertEqual(byte in EOL, p.is_eol, value)
            self.assertEqual(byte not in WHITESPACES and byte not in DELIMITERS, p.is_regular, value)
            self.assertEqual(byte in b'0123456789', p.is_digit, value)
            self.assertEqual(byte in b'0123456789abcdefABCDEF', p.is_hex_digit, value)

    def test_scans_stop_at_the_same_bytes_as_the_predicates(self):
        for value in range(256):
            byte = bytes([value])
            for block_size in (1, 3, 1024):
                data = b'ab' + byte + b'cd'
                p = parser(data, block_size)
                p.buffer.next()
                p.buffer.next()
                # whitespace run
                q = parser(byte + b'x', block_size)
                q.maybe_spaces()
                self.assertEqual(1 if byte in WHITESPACES else 0, q.buffer.position, value)
                # regular run
                if byte not in b'0123456789' and byte not in WHITESPACES + DELIMITERS:
                    q = parser(byte + b'x1', block_size)
                    self.assertEqual(byte + b'x1', q.token().encode('latin-1'), value)
                # a plain string is only ended by ( ) \ and CR
                q = parser(b'(' + byte + b')', block_size)
                if byte in (b'(', b'\\'):
                    self.assertEqual('error', outcome(q.string)[0], value)
                elif byte == b')':
                    self.assertEqual(('ok', b''), outcome(q.string), value)
                elif byte == b'\r':
                    self.assertEqual(('ok', b'\n'), outcome(q.string), value)
                else:
                    self.assertEqual(('ok', byte), outcome(q.string), value)


class ContentStreamWindowTest(unittest.TestCase):

    STREAM = (
        b'% heading comment\r\nq 1 0 0 1 10.5 -20 cm\n'
        b'BT /F1 12 Tf [(He) -250 (llo\\) w) 10 <6F72> 20 (ld)] TJ (a\r\nb) Tj '
        b"T* ' \" true false null nulls tx f* BI /W 1 /H 1 /BPC 8 /CS /G ID \x00 EI Q\n"
        b'%tail without newline'
    )

    def operators(self, block_size, offset=0):
        p = parser(self.STREAM, block_size, offset, ContentParser)
        found = []
        for item in p.objects():
            found.append((type(item).__name__, repr(getattr(item, 'name', None)),
                          repr(list(getattr(item, 'args', None) or []))))
        return found, p.buffer.position

    def test_block_size_does_not_change_the_result(self):
        expected = self.operators(1024)
        self.assertGreater(len(expected[0]), 10)
        for block_size in BLOCK_SIZES:
            self.assertEqual(expected, self.operators(block_size), block_size)

    def test_known_operators(self):
        names = [name for kind, name, args in self.operators(3)[0]]
        self.assertIn("'q'", names)
        self.assertIn("'TJ'", names)
        self.assertIn("'T*'", names)
        self.assertIn("'f*'", names)
        self.assertEqual("'Q'", names[-1])

    def test_token_followed_by_end_of_input(self):
        for block_size in BLOCK_SIZES:
            items = list(parser(b'1 2 m BT', block_size, 0, ContentParser).objects())
            self.assertEqual(['m', 'BT'], [str(item.name) for item in items])

    def test_inline_image_keyword_straddling_windows(self):
        data = b'q BI /W 1 /H 1 /BPC 8 /CS /G ID \x07 EI Q'
        for block_size in BLOCK_SIZES:
            items = list(parser(data, block_size, 0, ContentParser).objects())
            self.assertEqual(['q', None, 'Q'],
                             [getattr(item, 'name', None) and str(item.name) for item in items], block_size)


class IndirectReferenceScanTest(unittest.TestCase):

    CASES = [
        (b'12 0 R]', ('ref', 12, 0), 6), (b'12 0R]', ('ref', 12, 0), 5), (b'12\n\r 3\x00R', ('ref', 12, 3), 8),
        (b'12 0 Rx', ('ref', 12, 0), 6), (b'12 +3 R', ('ref', 12, 3), 7), (b'12 -0 R', ('ref', 12, 0), 7),
        (b'12 0 /R', 12, 2), (b'12 0 ]', 12, 2), (b'12 0]', 12, 2), (b'12]', 12, 2), (b'12/x', 12, 2),
        (b'12 /x', 12, 2), (b'12.5 0 R', Decimal('12.5'), 4), (b'12 .5 R', 12, 2), (b'12 0.5 R', 12, 2),
        (b'12 % c\n 0 R', ('ref', 12, 0), 11), (b'12 0 % c\nR', ('ref', 12, 0), 10), (b'12 R', 12, 2),
        (b'12 0 ', 12, 2), (b'12', 12, 2), (b'12 -1 R', 12, 2), (b'-12 0 R', -12, 3),
    ]

    def test_references_and_numbers_do_not_depend_on_window(self):
        for data, expected, position in self.CASES:
            for block_size in BLOCK_SIZES:
                p = parser(data, block_size)
                result = p.numeric_or_indirect_reference()
                if isinstance(expected, tuple):
                    self.assertEqual(('ref', result.num, result.gen), expected, (data, block_size))
                else:
                    self.assertEqual(expected, result, (data, block_size))
                    self.assertEqual(type(expected), type(result), (data, block_size))
                self.assertEqual(position, p.buffer.position, (data, block_size))


class BufferScanTest(unittest.TestCase):

    def test_take_and_skip_cross_windows_in_both_directions(self):
        import re
        letters = re.compile(b'[a-z]+')
        data = b'..abcdefghij..'
        for block_size in (1, 2, 3, 4, 100):
            buffer = Buffer(io.BytesIO(data), 0, block_size)
            self.assertEqual(b'', buffer.take(letters))
            buffer.next()
            buffer.next()
            self.assertEqual(b'abcdefghij', buffer.take(letters))
            self.assertEqual(12, buffer.position)
            self.assertEqual(b'.', buffer.current)
            # backward: re-enter the text from the right
            for _ in range(4):
                buffer.prev()
            self.assertEqual(b'ghij', buffer.take(letters))
            self.assertEqual(12, buffer.position)
            buffer = Buffer(io.BytesIO(data), 2, block_size)
            buffer.skip(letters)
            self.assertEqual(12, buffer.position)
            buffer.skip(letters)
            self.assertEqual(12, buffer.position)

    def test_take_at_the_end_of_input(self):
        import re
        digits = re.compile(b'[0-9]+')
        for block_size in (1, 3, 1024):
            buffer = Buffer(io.BytesIO(b'123'), 0, block_size)
            self.assertEqual(b'123', buffer.take(digits))
            self.assertIsNone(buffer.current)
            self.assertEqual(b'', buffer.take(digits))
            self.assertEqual(3, buffer.position)
            buffer = Buffer(io.BytesIO(b''), 0, block_size)
            self.assertEqual(b'', buffer.take(digits))
            self.assertEqual(0, buffer.position)


if __name__ == '__main__':
    unittest.main()
