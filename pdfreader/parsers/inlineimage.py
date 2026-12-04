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
        while self.current in WHITESPACES:
            if self.current == b'\x00':
                return False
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

    def _find_inline_image_end(self, start):
        """Locate the EI terminator, return (position, fallback_used).

        A strictly delimited EI followed by plausible content always wins.
        The first loosely delimited candidate (EI glued to the data on one
        side) is used only when no strict candidate exists.
        """
        search_position = start
        fallback_position = None
        while True:
            self.reset(search_position)
            distance = self.buffer.find(b'EI')
            if distance < 0:
                return fallback_position, fallback_position is not None
            position = self.buffer.position + distance
            if self._inline_image_end_is_valid(position):
                return position, False
            if fallback_position is None and self._inline_image_end_is_valid(
                    position, strict=False):
                fallback_position = position
            self.record_boundary_scan('inline_image_candidates_rejected')
            search_position = position + 2

    def _inline_image_data(self):
        start = self.buffer.position
        position, fallback_used = self._find_inline_image_end(start)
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
        res = InlineImage(entities, self._inline_image_data())
        return res


if __name__ == "__main__":
    import doctest
    doctest.testmod()
