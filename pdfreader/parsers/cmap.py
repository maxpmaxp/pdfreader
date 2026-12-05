import logging
log = logging.getLogger(__name__)

from ..exceptions import ParserException
from ..types.native import Name, Token, Integer, HexString, Array
from ..types.cmap import CodespaceRanges, MappedCodespaceRanges, CMapResource, Range, MapRange, BFChar
from .base import BasicTypesParser


class CMapParserException(ParserException):
    pass


class CMapParser(BasicTypesParser):
    """ Very poor implementation as we don't support PostScript language in full """

    exception_class = CMapParserException
    indirect_references_allowed = False

    def object_or_token(self):
        state = self.get_state()

        try:
            obj = super(CMapParser, self).object()
        except ParserException:
            self.set_state(state)
            obj = self.token()
        return obj

    def skip_until_name(self, name):
        while True:
            self.maybe_spaces_or_comments()
            if self.current is None:
                break
            obj = self.object_or_token()
            if isinstance(obj, Name) and obj == name:
                for _ in range(len(name) + 1): # as name contains leading /
                    self.prev()
                return True
        return False

    def skip_until_token(self, name):
        while True:

            if self.current is None:
                break
            self.maybe_spaces_or_comments()
            if self.current is None:
                break
            obj = self.object_or_token()
            if isinstance(obj, Token) and obj == name:
                for _ in range(len(name)):
                    self.prev()
                return True
        return False

    def cmap_name(self):
        self.skip_until_name('CMapName')
        self.expected_name('CMapName')
        self.maybe_spaces_or_comments()
        return self.name()

    def cmap(self):
        """
        >>> from pathlib import Path
        >>> samples_dir = Path(__file__).with_name('cmap-samples')

        >>> fd = (samples_dir / 'cmap-sample-missing-name.txt').open('rb')
        >>> cmap = CMapParser(fd).cmap()
        >>> cmap.name is None
        True
        >>> len(cmap.bf_ranges.ranges)
        7
        >>> cmap.bf_ranges['01']
        ' '

        >>> fd = (samples_dir / 'cmap-empty-name.txt').open('rb')
        >>> cmap = CMapParser(fd).cmap()
        >>> cmap.name
        ''
        >>> len(cmap.bf_ranges.ranges)
        1

        >>> fd = (samples_dir / 'cmap-sample-3.txt').open('rb')
        >>> cmap = CMapParser(fd).cmap()
        >>> cmap.name
        'Adobe-Identity-UCS'
        >>> len(cmap.bf_ranges.ranges)
        64
        >>> cmap.codespace_ranges
        <CodespaceRanges:ranges=[<Range:0000-FFFF>]>

        >>> fd = (samples_dir / 'cmap-sample.txt').open('rb')
        >>> cmap = CMapParser(fd).cmap()
        >>> cmap.name
        '83pv-RKSJ-H'
        >>> cmap.codespace_ranges
        <CodespaceRanges:ranges=[<Range:00-80>, <Range:8140-9FFC>, <Range:A0-DF>,  ...>
        >>> cmap.cid_ranges
        <MappedCodespaceRanges:ranges=[<MapRange:20-7E,1>, <MapRange:80-80,97>, <MapRang ...>
        >>> len(cmap.cid_ranges.ranges)
        222
        >>> cmap.notdef_ranges
        <MappedCodespaceRanges:ranges=[<MapRange:00-1F,1>]>
        >>> cmap.bf_ranges
        <MappedCodespaceRanges:ranges=[]>

        >>> fd = (samples_dir / 'cmap-sample-2.txt').open('rb')
        >>> cmap = CMapParser(fd).cmap()
        >>> cmap.name
        'Adobe-Identity-UCS'
        >>> len(cmap.bf_ranges.ranges)
        69

        >>> fd = (samples_dir / 'cmap-sample-bfrange-with-list.txt').open('rb')
        >>> cmap = CMapParser(fd).cmap()
        >>> cmap.name
        'Adobe-Identity-UCS'
        >>> len(cmap.bf_ranges.ranges)
        70
        >>> cmap.bf_ranges['0001']
        ' '
        >>> cmap.bf_ranges['0002']
        'U'
        >>> cmap.bf_ranges['0045']
        '6'

        >>> fd = (samples_dir / 'cmap-sample-bfrange-with-list.txt').open('rb')
        >>> cmap = CMapParser(fd).cmap()
        >>> cmap.name
        'Adobe-Identity-UCS'
        >>> len(cmap.bf_ranges.ranges)
        70
        >>> cmap.bf_ranges['0001']
        ' '
        >>> cmap.bf_ranges['0002']
        'U'
        >>> cmap.bf_ranges['0045']
        '6'

        """
        #/CIDInit /ProcSet findresource begin
        self.maybe_spaces_or_comments()
        self.expected_name('CIDInit')
        self.maybe_spaces_or_comments()
        self.expected_name('ProcSet')
        self.maybe_spaces_or_comments()
        self.expected_token("findresource")
        self.maybe_spaces_or_comments()
        self.expected_token("begin")
        self.maybe_spaces_or_comments()

        # <n> dict begin
        self.non_negative_int()
        self.maybe_spaces_or_comments()
        self.expected_token('dict')
        self.maybe_spaces_or_comments()
        self.expected_token('begin')
        self.maybe_spaces_or_comments()

        # begincmap
        self.expected_token('begincmap')
        self.maybe_spaces_or_comments()
        cmapname = None
        codespaceranges = CodespaceRanges()
        cidranges = MappedCodespaceRanges()
        cidchars = MappedCodespaceRanges()
        notdefranges = MappedCodespaceRanges()
        notdefchars = MappedCodespaceRanges()
        bfranges = MappedCodespaceRanges()
        bfchars = MappedCodespaceRanges()

        section_parsers = {
            "begincodespacerange": (codespaceranges, self._codespacerange),
            "begincidrange": (cidranges, lambda: self._mapped_codespacerange("cid")),
            "begincidchar": (cidchars, lambda: self._mapped_char("cid")),
            "beginnotdefrange": (notdefranges, lambda: self._mapped_codespacerange("notdef")),
            "beginnotdefchar": (notdefchars, lambda: self._mapped_char("notdef")),
            "beginbfrange": (bfranges, lambda: self._mapped_codespacerange("bf")),
            "beginbfchar": (bfchars, lambda: self._mapped_char("bf")),
        }

        while self.current is not None:
            self.maybe_spaces_or_comments()
            if self.current is None:
                break

            obj = self.object_or_token()
            if isinstance(obj, Name) and obj == "CMapName":
                self.maybe_spaces_or_comments()
                if cmapname is None and self.current == b"/":
                    cmapname = self.name()
            elif isinstance(obj, Token):
                if obj == "endcmap":
                    break
                section = section_parsers.get(obj)
                if section is not None:
                    ranges, parser = section
                    ranges.merge(parser())

        if cmapname is None:
            # Some real-world CMaps omit /CMapName entirely.
            log.debug("Missing /CMapName")

        cidranges.merge(cidchars)
        notdefranges.merge(notdefchars)
        bfranges.merge(bfchars)

        return CMapResource(cmapname,
                            codespace_ranges=codespaceranges,
                            cid_ranges=cidranges,
                            notdef_ranges=notdefranges,
                            bf_ranges=bfranges)

    def codespacerange(self):
        self.expected_token("begincodespacerange")
        return self._codespacerange()

    def _codespacerange(self):
        self.maybe_spaces_or_comments()
        res = CodespaceRanges()
        while self.current == b"<":
            cr_from = self.hexstring()
            self.maybe_spaces_or_comments()
            cr_to = self.hexstring()
            self.maybe_spaces_or_comments()
            res.add(self._new_range(Range, cr_from, cr_to))
        self.expected_token("endcodespacerange")
        return res

    def _new_range(self, range_class, *args):
        try:
            return range_class(*args)
        except ValueError as error:
            # unequal bound lengths, begin greater than end, not a hex string
            self.on_parser_error("Invalid range in a CMap: {}".format(error))

    def mapped_codespacerange(self, rangename):
        self.expected_token("begin{}range".format(rangename))
        return self._mapped_codespacerange(rangename)

    def _mapped_codespacerange(self, rangename):
        self.maybe_spaces_or_comments()
        res = MappedCodespaceRanges()
        while self.current == b"<":
            cr_from = self.hexstring()
            self.maybe_spaces_or_comments()
            cr_to = self.hexstring()
            self.maybe_spaces_or_comments()
            cid_from = self.object()
            if not isinstance(cid_from, (HexString, Integer, Array)):
                self.on_parser_error("Int, Hexstring or Array expected")
            if isinstance(cid_from, (Integer, HexString)):
                res.add(self._new_range(MapRange, cr_from, cr_to, cid_from))
            else:
                # Mapping represented as an array: one destination for each
                # code. An array shorter than the range maps the codes it
                # covers and leaves the rest unmapped; extra entries are ignored.
                codes = self._new_range(Range, cr_from, cr_to)
                if len(cid_from) < len(codes):
                    log.debug("Mapping array of {} entries is shorter than its range {}-{}".format(
                        len(cid_from), cr_from, cr_to))
                for v, dst in zip(codes, cid_from):
                    if not isinstance(dst, str):
                        self.on_parser_error("Hexstring or name expected in a mapping array")
                    res.add(BFChar(v, dst))
            self.maybe_spaces_or_comments()

        self.expected_token("end{}range".format(rangename))
        return res

    def mapped_char(self, rangename):
        self.expected_token("begin{}char".format(rangename))
        return self._mapped_char(rangename)

    def _mapped_char(self, rangename):
        self.maybe_spaces_or_comments()
        res = MappedCodespaceRanges()
        while self.current == b"<":
            src_code = self.hexstring()
            self.maybe_spaces_or_comments()
            dst_code = self.hexstring()
            self.maybe_spaces_or_comments()
            if rangename == 'bf':
                obj = BFChar(src_code, dst_code)
            else:
                obj = MapRange(src_code, src_code, dst_code)
            res.add(obj)
        self.expected_token("end{}char".format(rangename))
        return res


if __name__ == "__main__":
    import doctest
    doctest.testmod()
