import logging
import re

from ..buffer import Buffer
from ..constants import WHITESPACES, EOL, DELIMITERS, CR, LF, STRING_ESCAPED, DEFAULT_ENCODING
from ..types import *
from ..exceptions import BufferReadError, ParserException

log = logging.getLogger(__name__)

# Byte classes for the tokenizer fast paths. They are built from the character
# constants so that the bulk scans below always agree with ``is_whitespace``,
# ``is_delimiter`` and ``is_regular``.
_SPACE_CHARS = b''.join(re.escape(c) for c in WHITESPACES)
_DELIMITER_CHARS = b''.join(re.escape(c) for c in DELIMITERS)
_SPACES = re.compile(b'[' + _SPACE_CHARS + b']+')
_REGULARS = re.compile(b'[^' + _SPACE_CHARS + _DELIMITER_CHARS + b']+')
_REGULARS_NO_HASH = re.compile(b'[^' + _SPACE_CHARS + _DELIMITER_CHARS + b'#]+')
_DIGITS = re.compile(b'[0-9]+')
_EXPONENT_MARKS = (b'e', b'E')
_HEX_DIGITS = re.compile(b'[0-9A-Fa-f]+')
_BLANKS = re.compile(b'[ \t]+')
_COMMENT_BODY = re.compile(b'[^\r\n]+')
_STRING_PLAIN = re.compile(b'[^()\\\\\r]+')
# Shortcuts for ``numeric_or_indirect_reference``, which is tried for every
# number of an indirect object. ``_REFERENCE`` matches a complete ``n g R``;
# ``_NOT_A_REFERENCE`` matches a start the reference parser is sure to reject
# (a number followed by a delimiter, by a decimal point, or by something other
# than another number, ``R``, a sign or a comment). Anything else takes the
# general path.
_REFERENCE = re.compile(
    b'([0-9]{1,18})[' + _SPACE_CHARS + b']+([0-9]{1,18})[' + _SPACE_CHARS + b']*R')
_NOT_A_REFERENCE = re.compile(
    b'[0-9]+(?:[.' + b''.join(re.escape(c) for c in DELIMITERS if c != b'%') + b']'
    b'|[' + _SPACE_CHARS + b']+[^0-9+%' + _SPACE_CHARS + b'-]'
    b'|[' + _SPACE_CHARS + b']+[0-9]+[' + _SPACE_CHARS + b']*[^0-9R%' + _SPACE_CHARS + b'])')
_WHITESPACE_SET = frozenset(WHITESPACES)
_DELIMITER_SET = frozenset(DELIMITERS)
_EOL_SET = frozenset(EOL)

# Tells a parser's _stream() to read the declared /Length from the dictionary itself.
_UNSET = object()

#: Deepest nesting of arrays, dictionaries and literal-string parentheses the parsers accept.
#: Deeper input raises ParserException instead of exhausting the interpreter stack.
#: Real documents nest a handful of levels.
MAX_NESTING_DEPTH = 100


class BasicTypesParser(object):
    """ can parse basic PDF types  """

    exception_class = ParserException
    indirect_references_allowed = True
    empty_names_allowed = True
    exponents_allowed = False
    _depth = 0

    def __init__(self, fileobj_or_buffer, offset=0):
        # read once per parser, so the per-value depth check stays a plain comparison
        self._depth_limit = MAX_NESTING_DEPTH
        if isinstance(fileobj_or_buffer, Buffer):
            self.buffer = fileobj_or_buffer
        else:
            self.buffer = Buffer(fileobj_or_buffer, offset)

    @property
    def current(self):
        return self.buffer.current

    @property
    def is_eof(self):
        return self.buffer.is_eof

    def next(self):
        return self.buffer.next()

    def prev(self):
        return self.buffer.prev()

    def read(self, n):
        return self.buffer.read(n)

    def read_backward(self, n):
        return self.buffer.read_backward(n)

    def get_state(self):
        return self.buffer.get_state()

    def set_state(self, state):
        return self.buffer.set_state(state)

    def reset(self, n):
        try:
            return self.buffer.reset(n)
        except OverflowError:
            # an offset no file can have, e.g. a startxref of 10**30
            self.on_parser_error("Offset is out of range")

    @property
    def boundary_scan_stats(self):
        return dict(self.buffer.boundary_scan_stats)

    def record_boundary_scan(self, name, count=1):
        stats = self.buffer.boundary_scan_stats
        stats[name] = stats.get(name, 0) + count

    def on_parser_error(self, message):
        raise self.exception_class(
            message,
            recovery_action="repair or replace the malformed PDF",
        )

    def spaces(self):
        if self.is_whitespace:
            self.on_parser_error("Whitespace character expected")
        self.maybe_spaces()

    def maybe_spaces(self):
        self.buffer.skip(_SPACES)

    def maybe_spaces_or_comments(self):
        buffer = self.buffer
        buffer.skip(_SPACES)
        if buffer.current != b'%':
            return ''
        comments = []
        while buffer.current == b'%':
            comments.append(self.comment())
            buffer.skip(_SPACES)
        # return multiline comment
        return Comment("\n".join(comments))

    def eol(self):
        """ EOL is either CR or LF or the both """
        if self.current is None or self.current not in EOL:
            self.on_parser_error("EOL expected")
        self.maybe_eol()

    def maybe_eol(self):
        """ EOL is either CR or LF or the both except for the streams """
        if self.current == CR:
            self.next()
            if self.current == LF:
                self.next()
        elif self.current == LF:
            self.next()

    @property
    def is_eol(self):
        return self.buffer.current in _EOL_SET

    @property
    def is_whitespace(self):
        return self.buffer.current in _WHITESPACE_SET

    @property
    def is_delimiter(self):
        return self.buffer.current in _DELIMITER_SET

    @property
    def is_regular(self):
        current = self.buffer.current
        return current is not None and current not in _WHITESPACE_SET and current not in _DELIMITER_SET

    @property
    def is_digit(self):
        current = self.buffer.current
        return current is not None and current in b'0123456789'

    @property
    def is_hex_digit(self):
        current = self.buffer.current
        return current is not None and current in b'0123456789ABCDEFabcdef'

    def null(self):
        """
        null token

        >>> s = b'null'
        >>> BasicTypesParser(s, 0).null() is null
        True

        >>> s = b'none'
        >>> BasicTypesParser(s, 0).null()
        Traceback (most recent call last):
        ...
        pdfreader.exceptions.ParserException: null token expected
        """
        val = self.read(4)
        if val != b'null':
            self.on_parser_error("null token expected")
        return null

    def true(self):
        """
        true token

        >>> s = b'true'
        >>> BasicTypesParser(s, 0).true()
        True

        >>> s = b'True'
        >>> BasicTypesParser(s, 0).true()
        Traceback (most recent call last):
        ...
        pdfreader.exceptions.ParserException: true token expected
        """
        val = self.read(4)
        if val != b'true':
            self.on_parser_error("true token expected")
        return True

    def false(self):
        """
        false token


        >>> s = b'false'
        >>> BasicTypesParser(s, 0).false()
        False

        >>> s = b'False'
        >>> BasicTypesParser(s, 0).false()
        Traceback (most recent call last):
        ...
        pdfreader.exceptions.ParserException: false token expected
        """
        val = self.read(5)
        if val != b'false':
            self.on_parser_error("false token expected")
        return False

    def comment(self):
        """

        >>> s = b'%any occurance of %-sign outside of string or stream until EOL (not including) is a comment\\n'
        >>> BasicTypesParser(s, 0).comment()
        '%any occurance of %-sign outside of string or stream until EOL (not including) is a comment'

        Empty comment
        >>> s = b'%\\n'
        >>> BasicTypesParser(s, 0).comment()
        '%'

        Comment ending at EOF
        >>> s = b'%comment without trailing newline'
        >>> BasicTypesParser(s, 0).comment()
        '%comment without trailing newline'
        """
        if self.current != b"%":
            self.on_parser_error("% expected")
        # the body is everything up to (not including) CR, LF or the end of input
        line = self.next() + self.buffer.take(_COMMENT_BODY)
        if self.is_eol:
            self.eol()
        return Comment(line.decode(DEFAULT_ENCODING))

    def numeric(self):
        """

        >>> s = b'0'
        >>> BasicTypesParser(s, 0).numeric()
        0

        >>> s = b'123'
        >>> BasicTypesParser(s, 0).numeric()
        123

        >>> s = b'+123'
        >>> BasicTypesParser(s, 0).numeric()
        123

        >>> s = b'-123'
        >>> BasicTypesParser(s, 0).numeric()
        -123

        >>> s = b'-3.5'
        >>> BasicTypesParser(s, 0).numeric()
        Decimal('-3.5')

        >>> s = b'+3.0'
        >>> BasicTypesParser(s, 0).numeric()
        Decimal('3.0')

        >>> s = b'.01'
        >>> BasicTypesParser(s, 0).numeric()
        Decimal('0.01')

        >>> s = b'+.01'
        >>> BasicTypesParser(s, 0).numeric()
        Decimal('0.01')

        >>> s = b'-.01'
        >>> BasicTypesParser(s, 0).numeric()
        Decimal('-0.01')

        """
        is_negative = False
        is_integer = True
        current = self.buffer.current
        if current == b"+":
            self.next()
        elif current == b"-":
            is_negative = True
            self.next()
        fpart = b''

        # read integer part
        ipart = self.buffer.take(_DIGITS)

        # read point if exists
        if self.buffer.current == b'.':
            is_integer = False
            self.next()
            fpart = self.buffer.take(_DIGITS)

        if not ipart and not fpart:
            return self._number_without_digits(is_negative)

        if not ipart:
            ipart = b'0'
        if not fpart:
            fpart = b'0'

        if is_integer:
            try:
                val = int(ipart.decode(DEFAULT_ENCODING))
            except ValueError:
                # more digits than the interpreter converts (4300 by default)
                self.on_parser_error("Integer has too many digits")
        else:
            val = Decimal("{}.{}".format(ipart.decode(DEFAULT_ENCODING), fpart.decode(DEFAULT_ENCODING)))

        if is_negative:
            val = -val

        if self.exponents_allowed and self.buffer.current in _EXPONENT_MARKS:
            val = self._exponent(val)

        return val

    def _number_without_digits(self, is_negative):
        """ A sign and/or a decimal point with no digit: ``-.``, ``+-``, ``.``.
            An error here; content streams read it as 0 (see ``ContentParser``). """
        self.on_parser_error("Invalid numeric token")

    def _exponent(self, val):
        """ The number ``val`` is followed by ``e`` or ``E``: read an exponent
            (``1e5``, ``2.5E-3``) when one follows, otherwise leave it alone. """
        saved = self.get_state()
        self.next()
        sign = self.buffer.current
        if sign == b'+' or sign == b'-':
            self.next()
        digits = self.buffer.take(_DIGITS)
        if not digits or len(digits) > 3:
            self.set_state(saved)
            return val
        exponent = int(digits)
        if sign == b'-':
            exponent = -exponent
        if exponent >= 0 and isinstance(val, int):
            return val * 10 ** exponent
        return Decimal(val).scaleb(exponent)

    def non_negative_int(self):
        n = self.numeric()
        if not isinstance(n, Integer) or n < 0:
            self.on_parser_error("Non negative int expected")
        return n

    def name(self):
        """
        >>> s = b'/Name'
        >>> BasicTypesParser(s, 0).name()
        'Name'

        >>> s = b'/Name#20with#20spaces'
        >>> BasicTypesParser(s, 0).name()
        'Name with spaces'

        >>> s = b'/Name#with!^speci_#0_als#'
        >>> BasicTypesParser(s, 0).name()
        'Name#with!^speci_#0_als#'

        >>> s = b'/'
        >>> BasicTypesParser(s, 0).name()
        ''

        >>> s = b'/'
        >>> p = BasicTypesParser(s, 0)
        >>> p.empty_names_allowed = False
        >>> p.name()
        Traceback (most recent call last):
        ...
        pdfreader.exceptions.ParserException: Empty /Name found

        >>> s = b'Name'
        >>> BasicTypesParser(s, 0).name()
        Traceback (most recent call last):
        ...
        pdfreader.exceptions.ParserException: Name token expected
        """
        if self.current != b'/':
            self.on_parser_error("Name token expected")
        token = b''
        self.next()
        while True:
            token += self.buffer.take(_REGULARS_NO_HASH)
            if self.current != b'#':
                break
            self.next()
            code = b''
            for i in range(2):
                if not self.is_hex_digit:
                    break
                code += self.next()
            if len(code) == 2:
                # must be exactly 2 characters
                token += chr(int(code.decode(DEFAULT_ENCODING), 16)).encode(DEFAULT_ENCODING)
            else:
                # leave as is
                token += b'#' + code
        if not self.empty_names_allowed and not token:
            self.on_parser_error("Empty /Name found")

        return Name(token.decode(DEFAULT_ENCODING))

    def dictionary_or_stream_or_hexstring(self):
        if self.current != b"<":
            self.on_parser_error("Dict or hexstring expected")
        self.next()
        val = None
        if self.current == b"<":
            self.prev()
            val = self.dictionary()
            # stream may come after the dict
            self.maybe_spaces_or_comments()
            if self.current == b's':
                val = self._stream(val)
        elif self.is_hex_digit or self.is_whitespace or self.current == b'>':
            # < 09FF> and <> are possible
            self.prev()
            val = self.hexstring()
        else:
            self.on_parser_error("Dict, stream or hexstring expected")
        return val

    def dictionary(self):
        """

        >>> s = b'<<>>'
        >>> BasicTypesParser(s, 0).dictionary()
        {}

        >>> s = b'''<< /Type /Example
        ...            /Subtype /DictExample
        ...            /Version 0.01
        ...            /IntegerItem 12
        ...            /StringItem (a string)
        ...            /ArrayItem [1 2]
        ...            /ObjRef 12 0 R
        ...            /SubDictionary <<
        ...                                 /Item1 true
        ...                                 /Item2 false
        ...                                 /Item3 null
        ...                                 /Item4 (OK)
        ...                           >>
        ...         >>'''
        >>> expected = {'Type': 'Example', 'Subtype': 'DictExample', 'Version': Decimal('0.01'), 'IntegerItem': 12,
        ... 'StringItem': b'a string', 'ArrayItem': [1, 2], 'ObjRef': IndirectReference(12, 0),
        ... 'SubDictionary': {'Item1': True, 'Item2': False, 'Item3': None, 'Item4': b'OK'}}
        >>> BasicTypesParser(s, 0).dictionary() == expected
        True

        """
        pfx = self.read(2)
        if pfx != b'<<':
            self.on_parser_error("Dictionary expected")
        res = {}
        self.maybe_spaces_or_comments()
        while self.current != b'>':
            key = self.name()
            self.maybe_spaces_or_comments()
            res[key] = self.object()
            self.maybe_spaces_or_comments()
        self.next()
        if self.next() != b'>':
            self.on_parser_error("End of dictionary >> expected ")
        return res

    def stream(self):
        """
        Parses stream (dict + binary data)

        >>> s = b'''<<
        ... /Length 10
        ... >>
        ... stream\\r\\n***data***\\nendstream'''
        >>> BasicTypesParser(s, 0).stream()
        <Stream:len=10,data=b'***data***'>

        """
        d = self.dictionary()
        # binary data comes after dict
        self.maybe_spaces_or_comments()
        return self._stream(d)

    def _stream_length(self, d):
        """
        Returns the declared stream length if it can be trusted as a hint, otherwise ``None``.

        ``/Length`` is only a hint: it is accepted when it is an integer (not a
        boolean, real, name, reference, null, ...), is not negative and does not
        exceed the number of bytes left in the input. Anything else (including a
        missing entry) makes the caller locate the data by scanning for ``endstream``.

        >>> p = BasicTypesParser(b'0123456789ABC', 0)
        >>> p._stream_length(dict(Length=10)), p._stream_length(dict(Length=0))
        (10, 0)
        >>> p._stream_length(dict(Length=-1)) is None
        True
        >>> p._stream_length(dict(Length=1.0)) is None
        True
        >>> p._stream_length(dict(Length=True)) is None
        True
        >>> p._stream_length(dict(Length=10**15)) is None
        True
        >>> p._stream_length(dict()) is None
        True
        """
        length = d.get('Length')
        if not isinstance(length, int) or isinstance(length, bool) or length < 0:
            return None
        available = self.buffer.remaining_bytes()
        if available is not None and length > available:
            return None
        return length

    def _endstream_scan_limit(self):
        """ Most bytes to search for ``endstream`` when /Length is unusable (``None``: no limit) """
        return None

    def _unterminated_stream(self, state, length):
        """
        Data of a stream that has no ``endstream`` keyword, or ``None``.

        The parser state is rewound to the first byte of the data, and the
        data is the first of the following that is available: the declared
        ``/Length`` bytes when they end before ``endobj``; everything up to
        the ``endobj`` keyword; everything
        up to the end of the input (only when the search for ``endstream`` was
        not limited). The position is left behind the data, so that
        ``endobj`` follows when the file has it. A warning is logged.

        >>> d = dict(Length=3)
        >>> BasicTypesParser(b'stream\\nabcdef', 0)._stream(d).stream
        b'abc'
        >>> BasicTypesParser(b'stream\\nabc\\nendobj', 0)._stream(dict()).stream
        b'abc'
        >>> BasicTypesParser(b'stream\\nabc\\nendobj 5 0 obj', 0)._stream(dict(Length=20)).stream
        b'abc'
        >>> BasicTypesParser(b'stream\\nabc\\n', 0)._stream(dict()).stream
        b'abc'
        """
        limit = self._endstream_scan_limit()
        self.set_state(state)
        distance = self.buffer.find(b'endobj', max_bytes=limit)
        if length is not None and (distance < 0 or length <= distance):
            log.warning("endstream is missing: the data is the declared /Length")
            return self.read(length)
        if distance >= 0:
            log.warning("endstream is missing: the data ends at endobj")
        elif limit is None:
            distance = self.buffer.remaining_bytes()
            if distance is None:
                return None
            log.warning("endstream is missing: the data ends with the input")
        else:
            return None
        data = self.read(distance)
        while data and data[-1:] in EOL:
            data = data[:-1]
        return data

    def _stream(self, d, declared_length=_UNSET):
        """
        Parses binary data which is part of Stream object itself

        >>> d = dict(Length=10)

        >>> s = b'stream\\r\\n***data***\\nendstream'
        >>> BasicTypesParser(s, 0)._stream(d).stream
        b'***data***'

        >>> s = b'stream\\n***data***\\r\\nendstream'
        >>> BasicTypesParser(s, 0)._stream(d).stream
        b'***data***'

        >>> s = b'stream\\n***data***\\rendstream'
        >>> BasicTypesParser(s, 0)._stream(d).stream
        b'***data***'

        Work around wrong length. See https://github.com/maxpmaxp/pdfreader/issues/68
        1. Length greater than real data length
        >>> d = dict(Length=2)
        >>> s = b'''stream\\n\\nendstream\\n\\n\\n\\n\\n\\n'''
        >>> BasicTypesParser(s, 0)._stream(d).stream
        b''

        2. Length less than real data length
        >>> d = dict(Length=1)
        >>> s = b'''stream\\n***data***\\nendstream\\n\\n\\n\\n\\n'''
        >>> BasicTypesParser(s, 0)._stream(d).stream
        b'***data***'
        """
        if declared_length is _UNSET:
            declared_length = d.get('Length')
        length = self._stream_length(d)
        token = self.read(6)
        if token != b'stream':
            self.on_parser_error("stream expected")
        # `stream` keyword must be followed by CR+LF or by LF, but NOT by CR alone
        ch = self.next()
        if ch == b' ' or ch == b'\t':
            # Blanks between the keyword and the EOL are not data
            # (a producer's trailing space); blanks followed by data are.
            after_blank = self.get_state()
            self.buffer.skip(_BLANKS)
            if self.buffer.current == CR or self.buffer.current == LF:
                ch = self.next()
            else:
                self.set_state(after_blank)
        if ch == CR:
            ch = self.next()
        if ch != LF:
            logging.debug("Missing LF after `stream` token - [CR]LF expected. Trying to proceed.")
            self.prev()

        state = self.get_state()

        data = None
        if length is not None:
            try:
                data = self.read(length)
                # According to the spec EOL should be after the data and before endstream
                # But some files do not follow this.
                #
                # See data/leesoil-cases-2.pdf
                #
                # self.eol()
                self.maybe_spaces()
                if self.read(9) != b'endstream':
                    data = None
            except BufferReadError:
                data = None
        if data is None:
            # /Length is a hint only: it is missing, unusable, or does not
            # lead to `endstream`. Work around it by scanning for the keyword.
            # See https://github.com/maxpmaxp/pdfreader/issues/68
            logging.debug("Wrong stream length: {}. Trying to work around the issue.".format(length))
            self.record_boundary_scan('endstream_fallbacks')
            err_state = self.get_state()
            self.set_state(state)
            data = self.buffer.read_until(b'endstream', max_bytes=self._endstream_scan_limit())
            if data is None:
                data = self._unterminated_stream(state, length)
                if data is None:
                    self.set_state(err_state)
                    self.on_parser_error("endstream expected")
            else:
                while data and data[-1:] in EOL:
                    data = data[:-1]

        if 'Length' not in d:
            # Stream requires /Length. A missing entry is filled with the real data length.
            d['Length'] = len(data)
        return Stream(d, data, declared_length)

    def hexstring(self):
        """
        >>> s = b'<01020a0B>'
        >>> BasicTypesParser(s, 0).hexstring()
        '01020A0B'


        >>> s = b'<0>'
        >>> BasicTypesParser(s, 0).hexstring()
        '00'

        >>> s = b'<01 AA FF 1>'
        >>> BasicTypesParser(s, 0).hexstring()
        '01AAFF10'

        >>> s = b'<>'
        >>> BasicTypesParser(s, 0).hexstring()
        ''

        >>> s = b'<0011XX>'
        >>> BasicTypesParser(s, 0).hexstring()
        Traceback (most recent call last):
        ...
        pdfreader.exceptions.ParserException: Wrong hexadecimal string

        """
        if self.current != b"<":
            self.on_parser_error("Hexadecimal string expected")
        self.next()
        token = b''
        self.maybe_spaces_or_comments()
        while True:
            digits = self.buffer.take(_HEX_DIGITS)
            if not digits:
                break
            token += digits
            self.maybe_spaces_or_comments()

        ch = self.next()
        if ch != b'>':
            self.on_parser_error("Wrong hexadecimal string")
        if len(token) % 2:
            # if there is an odd number of digits - the last one should be assumed 0
            token += b'0'
        return HexString(token.decode(DEFAULT_ENCODING).upper())

    def array(self):
        """

        >>> s = b'[]'
        >>> BasicTypesParser(s, 0).array()
        []

        >>> s = b'[-1.5 <AABBCC> (Regular string) <</Name /Value>> 0 10 5 R]'
        >>> BasicTypesParser(s, 0).array()
        [Decimal('-1.5'), 'AABBCC', b'Regular string', {'Name': 'Value'}, 0, <IndirectReference:n=10,g=5>]

        """
        if self.current != b'[':
            self.on_parser_error("Array expected")
        self.next()
        array = Array()
        self.maybe_spaces_or_comments()
        while self.current != b']':
            array.append(self.object())
            self.maybe_spaces_or_comments()
        self.next()  # skip enclosing bracket
        return array

    def string(self):
        """
        The following are valid literal strings

        >>> s = b'(This is a string)'
        >>> BasicTypesParser(s, 0).string()
        b'This is a string'

        >>> s = b'''(Strings may contain newlines
        ... and such.)'''
        >>> BasicTypesParser(s, 0).string()
        b'Strings may contain newlines\\nand such.'

        >>> s = b'''(Strings may contain balanced parenthesis () and special characters (*!&}^% and so on).)'''
        >>> BasicTypesParser(s, 0).string()
        b'Strings may contain balanced parenthesis () and special characters (*!&}^% and so on).'

        Empty strings are allowed
        >>> s = b'()'
        >>> BasicTypesParser(s, 0).string()
        b''

        Multiline strings come with reverse solidus wollowed by CR, LF or the both.
        >>> s = b'''(This is \\
        ... a multiline \\
        ... string)'''
        >>> BasicTypesParser(s, 0).string()
        b'This is a multiline string'

        >>> s = b'(This string has escaped chars in it \\\\n\\\\r\\\\t\\\\b\\\\f\\\\(\\\\)\\\\\\\\)'
        >>> BasicTypesParser(s, 0).string()
        b'This string has escaped chars in it \\n\\r\\t\\x08\\x0c()\\\\'

        >>> s = b'(This string contains 2 \\\\245octal characters\\\\307)'
        >>> BasicTypesParser(s, 0).string()
        b'This string contains 2 ¥octal charactersÇ'

        >>> s = b'(The octal ddd may contain 1,2 or 3 octal digits: \\\\2,\\\\20,\\\\245)'
        >>> BasicTypesParser(s, 0).string()
        b'The octal ddd may contain 1,2 or 3 octal digits: \\x02,\\x10,¥'

        >>> s = b'(\\\\0053 denotes 2 characters Ctl+E followed by the digit 3)'
        >>> BasicTypesParser(s, 0).string()
        b'\\x053 denotes 2 characters Ctl+E followed by the digit 3'
        """

        if self.current != b'(':
            self.on_parser_error("String expected")
        val = b''
        self.next()
        while True:
            val += self.buffer.take(_STRING_PLAIN)
            ch = self.next()
            if ch is None:
                self.on_parser_error("Unterminated string")
            if ch == b'(':
                self.prev()
                self._depth += 1
                try:
                    if self._depth > self._depth_limit:
                        self._too_deep()
                    val += b"(" + self.string() + b")"
                finally:
                    self._depth -= 1
            elif ch == b'\\':
                ch = self.next()
                if ch is None:
                    self.on_parser_error("Unterminated string")
                if ch in b"01234567":
                    # octal code comes up to 3 characters
                    code = ch
                    for _ in range(2):
                        if self.current is None or self.current not in b"01234567":
                            break
                        code += self.next()
                    # high-order overflow is ignored (ISO 32000-1, 7.3.4.2)
                    val += bytes([int(code, 8) & 0xFF])
                elif ch in EOL:
                    # multiline string - just skip
                    self.prev()
                    self.eol()
                else:
                    # a reverse solidus before any other character is ignored
                    val += STRING_ESCAPED.get(ch, ch)
            elif ch == b')':
                break
            elif ch == CR:
                # a raw CR or CR LF inside a string reads as a single LF
                if self.current == LF:
                    self.next()
                val += LF
        return String(val)

    def _get_parser(self):
        method = None
        current = self.buffer.current
        if current == b'<':
            method = self.dictionary_or_stream_or_hexstring
        elif current == b'[':
            method = self.array
        elif current == b'(':
            method = self.string
        elif current == b'n':
            method = self.null
        elif current == b'f':
            method = self.false
        elif current == b't':
            method = self.true
        elif current in b'+-.':
            method = self.numeric
        elif current in b'1234567890':
            if self.indirect_references_allowed:
                method = self.numeric_or_indirect_reference
            else:
                method = self.numeric
        elif current == b"/":
            method = self.name
        return method

    def _too_deep(self):
        self.on_parser_error(
            "Objects are nested more than {} levels deep".format(self._depth_limit))

    def object(self):
        val = None
        self.maybe_spaces_or_comments()
        if self.buffer.current is None:
            self.on_parser_error("Unexpected end of input")
        method = self._get_parser()
        if not method:
            self.on_parser_error("Unexpected token")
        self._depth += 1
        try:
            if self._depth > self._depth_limit:
                self._too_deep()
            val = method()
        except RecursionError:
            # the interpreter limit is lower than MAX_NESTING_DEPTH allows for
            if self._depth > 1:
                raise
            self._too_deep()
        finally:
            self._depth -= 1
        return val

    def indirect_reference(self):
        """
        >>> s = b'10 5 R'
        >>> BasicTypesParser(s, 0).indirect_reference()
        <IndirectReference:n=10,g=5>

        """
        num = self.non_negative_int()
        self.maybe_spaces_or_comments()
        gen = self.non_negative_int()
        self.maybe_spaces_or_comments()
        ch = self.next()
        if ch != b'R':
            self.on_parser_error('R keyword expected')
        return IndirectReference(num, gen)

    def numeric_or_indirect_reference(self):
        buffer = self.buffer
        data = buffer.data
        index = buffer.index
        if 0 <= index < len(data):
            found = _REFERENCE.match(data, index)
            if found is not None:
                buffer.index = found.end()
                return IndirectReference(int(found.group(1)), int(found.group(2)))
            if _NOT_A_REFERENCE.match(data, index) is not None:
                return self.numeric()
        state = self.get_state()
        try:
            val = self.indirect_reference()
        except ParserException:
            self.set_state(state)
            val = self.numeric()
        return val

    def token(self):
        """ just a token which does not belong to any of PDF types like: def, findresource, ET, BT
            >>> s = b'def'
            >>> BasicTypesParser(s, 0).token()
            'def'

            >>> s = b'T*'
            >>> BasicTypesParser(s, 0).token()
            'T*'

            >>> s = b'10T*'
            >>> BasicTypesParser(s, 0).token()
            Traceback (most recent call last):
            ...
            pdfreader.exceptions.ParserException: Regular non-digit character expected
        """
        if not self.is_regular or self.is_digit:
            self.on_parser_error("Regular non-digit character expected")

        token = self.buffer.take(_REGULARS)
        return Token(token.decode(DEFAULT_ENCODING))

    def expected_name(self, value):
        name = self.name()
        if name != value:
            self.on_parser_error("%s expected".format(value))
        return name

    def expected_token(self, value):
        token = self.token()
        if token != value:
            self.on_parser_error("%s expected".format(value))
        return token

    def expected_numeric(self, value):
        n = self.numeric()
        if n != value:
            self.on_parser_error("%s expected".format(value))
        return n


if __name__ == "__main__":
    import doctest
    doctest.testmod()
