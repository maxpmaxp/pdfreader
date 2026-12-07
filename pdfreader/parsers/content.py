import logging
log = logging.getLogger(__name__)

from .base import BasicTypesParser
from ..types.content import Operator, InlineImage
from ..types.native import null, Token
from .inlineimage import InlineImageParser


class ContentParser(BasicTypesParser):
    """ Page.Content parser

        Generates page stream objects:
        - Commands with operands, which are native PDF types (bool, Decimal, String etc.)
        - Inline images

    """

    indirect_references_allowed = False

    #: Numbers such as ``1e5`` and ``2.5E-3`` are not PDF syntax, but a few
    #: producers write them; they are read as the number they mean (exponent
    #: of up to three digits) instead of a number followed by an unknown
    #: operator ``e5``.
    exponents_allowed = True

    def objects(self):
        """ Returns list of content objects as they follow in the document """
        operands = []
        self.maybe_spaces_or_comments()
        while self.buffer.current:
            obj = self.object()
            if isinstance(obj, InlineImage):
                if operands:
                    log.debug("Skipping heading operands for inline image: {}".format(operands))
                operands = []
                yield obj
            elif self.is_operator(obj):
                op = Operator(obj, operands)
                yield op
                operands = []
            else:
                operands.append(obj)
            self.maybe_spaces_or_comments()
        if operands:
            log.debug("Skipping trailing operands at the end of stream: {}".format(operands))

    def _number_without_digits(self, is_negative):
        """ A number token with no digit (``-.``, ``.``, ``+``) is read as 0
            and a doubled sign (``--5``) as one sign, as common readers do:
            a damaged number must not hide the rest of the page.

            >>> ContentParser(b'-. ').numeric()
            0
            >>> ContentParser(b'+- ').numeric()
            0
            >>> ContentParser(b'--5 ').numeric()
            -5
            >>> ContentParser(b'1e3 ').numeric()
            1000
            >>> ContentParser(b'2.5E-1 ').numeric()
            Decimal('0.25')
        """
        buffer = self.buffer
        while buffer.current is not None and buffer.current in b'+-':
            self.next()
        if buffer.current is not None and buffer.current in b'.0123456789':
            val = self.numeric()
            return -val if is_negative else val
        log.warning("Invalid number in content stream, read as 0")
        return 0

    @staticmethod
    def is_operator(obj):
        """
        >>> ContentParser.is_operator(Token("Tj"))
        True
        >>> ContentParser.is_operator(Token("T*"))
        True
        >>> ContentParser.is_operator(Token("'"))
        True
        >>> ContentParser.is_operator(Token('"'))
        True
        >>> ContentParser.is_operator(Token('1rna'))
        False
        """
        return isinstance(obj, Token) and obj[0] not in '/01234567890+-.<[('

    def null_false_true_token(self):
        val = self.token()
        if val == 'null':
            val = null
        elif val == 'true':
            val = True
        elif val == 'false':
            val = False
        return val

    def _get_parser(self):
        current = self.buffer.current
        if current is not None and current in b'nft':
            # work around tokens which starts the same as null, false, true
            method = self.null_false_true_token
        else:
            method = super(ContentParser, self)._get_parser()
        if method is None:
            # assume token
            method = self.token
            # parse known content objects as objects rather than just tokens
            val = method()
            if val == 'BI':
                # the inline image parser reads the keyword itself
                self.buffer.index -= len(val)
                method = self.bi_ei
            else:
                self._token_value = val
                method = self._parsed_token
        return method

    def _parsed_token(self):
        """ the token ``_get_parser`` has just read """
        return self._token_value

    def bi_ei(self):
        """ returns InlineImage """
        p = InlineImageParser(self.buffer)
        p._depth = self._depth
        p._depth_limit = self._depth_limit
        return p.inline_image()
