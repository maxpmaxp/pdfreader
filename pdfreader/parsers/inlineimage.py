import re

from ..constants import WHITESPACES
from ..types.content import InlineImage
from ..types.native import Token
from .base import BasicTypesParser


class InlineImageParser(BasicTypesParser):
    """ BI/EI section parser

    >>> content = b'BI/D [1 0]/IM true /W 1800 /H 3113 /BPC 1 /F /CCITTFaxDecode /DecodeParms << /K -1 /Columns 1800 /Rows 3113 /BlackIs1 true >> ID <SOME-BINARY-CONTENT> EI'
    >>> img = InlineImageParser(content).inline_image()
    >>> img.dictionary['W']
    1800
    >>> img.dictionary['D']
    [1, 0]
    >>> img.data
    b'<SOME-BINARY-CONTENT>'

    """

    indirect_references_allowed = False

    def _get_parser(self):
        method = super(InlineImageParser, self)._get_parser()
        if method is None:
            # assume token
            method = self.token
        return method

    def entities(self):
        res = {}
        self.maybe_spaces_or_comments()
        while self.current != b'I': # all entities come before ID, then - binary data comes
            key = self.name()
            self.maybe_spaces_or_comments()
            val = self.object()
            if isinstance(val, Token):
                self.on_parser_error("Unexpected token: {}".format(val))
            res[key] = val
            self.maybe_spaces_or_comments()
        self.next()
        if self.next() != b'D':
            self.on_parser_error("ID expected ")
        return res

    def _regular_content_is_plausible(self):
        token_length = 0
        while self.current is not None and not self.is_whitespace \
                and not self.is_delimiter and token_length < 32:
            value = ord(self.next())
            if value < 33 or value > 126:
                return False
            token_length += 1
        if token_length == 32 and self.current is not None \
                and not self.is_whitespace and not self.is_delimiter:
            return False
        self.maybe_spaces()
        if self.current is None:
            return True
        value = ord(self.current)
        return 33 <= value <= 126

    def _following_content_is_plausible(self):
        first = True
        while self.current in WHITESPACES:
            # A NUL byte is white space, but a NUL after other white space
            # that follows EI is far more likely binary data than syntax. A
            # NUL right behind EI is the separator itself (``EI\x00Q``).
            if self.current == b'\x00' and not first:
                return False
            first = False
            self.next()
        if self.current == b'%':
            self.maybe_spaces_or_comments()
        if self.current is None:
            return True

        value = ord(self.current)
        if value < 33 or value > 126:
            return False
        if self.current in b'()<>[]{}/%':
            return True
        return self._regular_content_is_plausible()

    def _inline_image_end_is_valid(self, position, strict=True):
        """Validate EI delimiters and bounded following PDF syntax."""
        state = self.get_state()
        try:
            self.reset(position - 1)
            before = self.current
            self.reset(position + 2)
            after = self.current
            if strict:
                delimiters_are_valid = before in WHITESPACES and (
                    after is None or after in WHITESPACES)
            else:
                delimiters_are_valid = before in WHITESPACES \
                    or after in WHITESPACES
            if not delimiters_are_valid:
                return False
            return self._following_content_is_plausible()
        finally:
            self.set_state(state)

    @staticmethod
    def _expected_data_length(dictionary):
        """Length of unfiltered image data, or None when not computable."""
        if not dictionary:
            return None
        get = lambda *keys: next(
            (dictionary[k] for k in keys if k in dictionary), None)
        if get('F', 'Filter') not in (None, []):
            return None
        width, height = get('W', 'Width'), get('H', 'Height')
        if get('IM', 'ImageMask') is True:
            bpc, components = 1, 1
        else:
            bpc = get('BPC', 'BitsPerComponent')
            colorspace = get('CS', 'ColorSpace')
            if isinstance(colorspace, list) and colorspace[:1] in (
                    ['I'], ['Indexed']):
                components = 1
            else:
                components = {
                    'G': 1, 'DeviceGray': 1, 'RGB': 3, 'DeviceRGB': 3,
                    'CMYK': 4, 'DeviceCMYK': 4,
                }.get(colorspace) if isinstance(colorspace, str) else None
        values = (width, height, bpc, components)
        if any(type(v) is not int or v <= 0 for v in values):
            return None
        return (width * bpc * components + 7) // 8 * height

    def _span_looks_like_content_stream(self, begin, end):
        """True when buffer[begin:end] holds another inline image or a text
        object, i.e. a later EI cannot terminate the image that started
        before `begin`."""
        state = self.get_state()
        try:
            self.reset(begin)
            span = self.read(end - begin)
        finally:
            self.set_state(state)
        tokens = [t for t in re.split(rb'[\x00\t\n\x0c\r ]+', span) if t]
        if b'BT' in tokens or b'ET' in tokens:
            return True
        return b'BI' in tokens and b'ID' in tokens[tokens.index(b'BI'):]

    def _find_inline_image_end(self, start, dictionary=None):
        """Locate the EI terminator, return (position, fallback_used).

        Policy:
        * a candidate that yields exactly the length computed from an
          unfiltered image dictionary wins;
        * otherwise a strictly delimited EI followed by plausible content
          wins over an earlier loosely delimited one (EI glued to the data),
          unless the text between them looks like content-stream structure
          (another inline image or a text object), in which case the strict
          EI belongs to later content and the loose candidate is the end;
        * the first loose candidate is used when no strict one exists.
        """
        expected = self._expected_data_length(dictionary)
        search_position = start
        fallback_position = None
        while True:
            self.reset(search_position)
            distance = self.buffer.find(b'EI')
            if distance < 0:
                return fallback_position, fallback_position is not None
            position = self.buffer.position + distance
            strict = self._inline_image_end_is_valid(position)
            loose = strict or self._inline_image_end_is_valid(
                position, strict=False)
            if loose and expected is not None:
                self.reset(position - 1)
                length = position - start - (
                    1 if self.current in WHITESPACES else 0)
                if length == expected:
                    return position, not strict
                if self.buffer.peek_at(position + 2, 1) == b'\x00':
                    # EI + NUL is accepted as a separator only when the
                    # data length is the one the dictionary implies;
                    # otherwise it is more likely inside binary data
                    self.record_boundary_scan('inline_image_candidates_rejected')
                    search_position = position + 2
                    continue
            if strict:
                if fallback_position is not None and \
                        self._span_looks_like_content_stream(
                            fallback_position + 2, position):
                    return fallback_position, True
                return position, False
            if fallback_position is None and loose:
                fallback_position = position
            self.record_boundary_scan('inline_image_candidates_rejected')
            search_position = position + 2

    def _inline_image_data(self, dictionary=None):
        start = self.buffer.position
        position, fallback_used = self._find_inline_image_end(
            start, dictionary)
        if fallback_used:
            self.record_boundary_scan('inline_image_fallbacks')
        if position is None:
            self.on_parser_error("EI expected")

        self.reset(start)
        self.reset(position - 1)
        leading_delimiter = self.current in WHITESPACES
        self.reset(start)
        data_length = position - start - 1 if leading_delimiter \
            else position - start
        data = self.read(data_length)
        self.reset(position + 2)
        if not leading_delimiter and self.current in WHITESPACES:
            self.next()
        return data

    def inline_image(self):
        token = self.object()
        if token != 'BI':
            self.on_parser_error("Unexpected token")
        entities = self.entities()
        if not self.is_whitespace:
            self.on_parser_error("Whitespace expected")
        self.next()
        res = InlineImage(entities, self._inline_image_data(entities))
        return res


if __name__ == "__main__":
    import doctest
    doctest.testmod()
