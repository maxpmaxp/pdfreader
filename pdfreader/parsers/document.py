import logging
import re

from ..constants import WHITESPACE_CODES, EOL, SP
from ..exceptions import (
    EncryptionException, FilterException, ParseException, ParserException, ParserLimitError,
)
from ..safety import RecoveryReport, normalize_safety_limits
from ..types import *
from ..types.xref import TYPE_FREE, TYPE_IN_USE

from .base import BasicTypesParser

log = logging.getLogger(__name__)


class BruteForceRecursion(Exception):
    """A lookup needs an object that a brute-force scan has not reached yet."""

    def __init__(self, awaited=None):
        super(BruteForceRecursion, self).__init__(awaited)
        self.awaited = awaited  # (num, gen) of the awaited object, when known


class CyclicXrefChainError(ParserException):
    """The ``/Prev`` chain of cross-reference sections loops back (never recovered from)."""


class PDFParser(BasicTypesParser):

    xref_batch_size = 4096
    _max_xref_sections = None  # set from SafetyLimits by RegistryPDFParser
    PDF_HEADER = re.compile(br"^%PDF-(\d\.\d)", re.MULTILINE)
    IPS_HEADER = re.compile(br"^%IPS-Adobe-\d\.\d PDF-(\d\.\d)", re.MULTILINE)

    @staticmethod
    def is_empty_line(bline):
        """
        Checks if a bytes line is empty regarding PDF syntax

        >>> from pdfreader.constants import WHITESPACES
        >>> PDFParser.is_empty_line(b''.join(WHITESPACES))
        True

        >>> PDFParser.is_empty_line(b''.join(WHITESPACES) + b''.join(WHITESPACES))
        True

        >>> PDFParser.is_empty_line(b'')
        True

        >>> PDFParser.is_empty_line(b'%PDF-1.6\\n\\n')
        False

        >>> PDFParser.is_empty_line(b'%%EOF')
        False
        """
        return bline == b'' or all(c in WHITESPACE_CODES for c in bline)

    def indirect_object(self):
        """
        >>> s = b'''12 0 obj
        ...     (Brilling)
        ... endobj'''
        >>> PDFParser(s, 0).indirect_object()
        <IndirectObject:n=12,g=0,v=b'Brilling'>

        # Stream without `endobj`. See https://github.com/maxpmaxp/pdfreader/issues/64
        >>> s = b'''12 0 obj
        ... << /Length 10 >>
        ... stream\\r\\n***data***\\nendstream
        ... 13 0 obj
        ... null
        ... endobj'''
        >>> p = PDFParser(s, 0)
        >>> p.indirect_object()
        <IndirectObject:n=12,g=0,v=<Stream:len=10,data=b'***data***'>>
        >>> p.indirect_object()
        <IndirectObject:n=13,g=0,v=None>
        """
        num = self.non_negative_int()
        self.maybe_spaces_or_comments()
        gen = self.non_negative_int()

        self.maybe_spaces_or_comments()
        token = self.read(3)
        if token != b"obj":
            self.on_parser_error("obj expected")

        self.maybe_spaces_or_comments()
        val = self.object()
        self.maybe_spaces_or_comments()

        token = self.read(6)
        if token != b"endobj":
            if isinstance(val, Stream):
                # See https://github.com/maxpmaxp/pdfreader/issues/64
                # Allow indirect stream objects without endobj
                # TODO: Should we allow this for other objects?
                for _ in range(6): self.prev()
            else:
                self.on_parser_error("endobj expected")

        obj = IndirectObject(num, gen, val)
        return obj

    def startxref(self):
        """ Can be in the doc body if any incremental updates done

            >>> s = b'''startxref
            ...     0'''
            >>> PDFParser(s, 0).startxref()
            <StartXRef: 0>
        """
        token = self.read(9)
        if token != b'startxref':
            self.on_parser_error('startxref expected')
        self.maybe_spaces_or_comments()
        offset = self.non_negative_int()
        return StartXRef(offset)

    def pdf_header(self):
        """
        1. Acrobat viewers require only that the header start somewhere within the first 1024 bytes of the file
        2. Acrobat viewers will also accept a header in the form of
        %IPS-Adobe-N.n PDF-M.m

        PDF 2.0 uses the same header syntax.

        >>> f = b'%PDF-2.0\\nblablablanblablabla'
        >>> PDFParser(f).pdf_header()
        <PDF Header:v=2.0 (major=2, minor=0), offset=0)>

        >>> f = b'%PDF-1.6\\nblablablanblablabla'
        >>> PDFParser(f).pdf_header()
        <PDF Header:v=1.6 (major=1, minor=6), offset=0)>

        >>> f = b'%IPS-Adobe-1.3 PDF-1.6\\nblablabla'
        >>> PDFParser(f).pdf_header()
        <PDF Header:v=1.6 (major=1, minor=6), offset=0)>

        >>> f = b'%some custom heading\\n%PDF-1.5\\nblablabla'
        >>> PDFParser(f).pdf_header()
        <PDF Header:v=1.5 (major=1, minor=5), offset=21)>

        >>> f = b'%some custom heading\\n%IPS-Adobe-1.3 PDF-1.6\\nblablabla'
        >>> PDFParser(f).pdf_header()
        <PDF Header:v=1.6 (major=1, minor=6), offset=21)>

        Test missing header and one out of 1024 leading bytes

        >>> f = b' '*1030 + b'\\n%PDF-1.5\\nblablabla'
        >>> PDFParser(f).pdf_header()
        Traceback (most recent call last):
        ...
        pdfreader.exceptions.ParserException: No PDF header found

        The header has to start, not to end, within the first 1024 bytes

        >>> f = b' '*1020 + b'\\n%PDF-1.5\\nblablabla'
        >>> PDFParser(f).pdf_header()
        <PDF Header:v=1.5 (major=1, minor=5), offset=1021)>


        >>> f = b'\\nblablabla'*100
        >>> PDFParser(f).pdf_header()
        Traceback (most recent call last):
        ...
        pdfreader.exceptions.ParserException: No PDF header found

        """
        self.reset(0)
        size = len("%IPS-Adobe-1.3 PDF-1.6") # max header size

        window = self.read(size)
        n_read = size
        m = self.PDF_HEADER.search(window) or self.IPS_HEADER.search(window)
        while m is None and n_read < 1024 + size and not self.is_eof:
            window = window[1:] + self.next()
            n_read += 1
            m = self.PDF_HEADER.search(window) or self.IPS_HEADER.search(window)
            
        if m is None:
            self.on_parser_error("No PDF header found")

        # return current to the beginning of the header
        for _ in range(size):
            self.prev()

        offset = self.buffer.position + m.start()
        if offset >= 1024:
            self.on_parser_error("No PDF header found")
        return PDFHeader(m.groups()[0].decode(DEFAULT_ENCODING), offset=offset)

    def pdf_trailer(self, index_data=None):
        """

        #>>> fd = open('data/tyler-or-DocumentFragment.pdf','rb')
        #>>> fd = open('data/fw8ben.pdf','rb')
        #>>> fd = open('data/leesoil-cases-2.pdf','rb')
        #>>> p = PDFParser(fd).pdf_trailer()

        """
        if index_data is not None:
            return index_data.trailer

        xref_offset = self.xref_offset()
        base = self._xref_base = self._section_base(xref_offset)
        all_xrefs = []
        first_params = None
        visited_offsets = set()
        pending = xref_offset
        while pending is not None:
            if pending in visited_offsets:
                raise CyclicXrefChainError(
                    "Cyclic xref chain: /Prev points back to a visited section",
                    recovery_action="repair or replace the malformed PDF",
                )
            visited_offsets.add(pending)
            if self._max_xref_sections is not None and len(visited_offsets) > self._max_xref_sections:
                raise ParserLimitError(
                    "The chain of cross-reference sections is longer than the limit of {}.".format(
                        self._max_xref_sections),
                    resource="max_xref_sections",
                    recovery_action="raise SafetyLimits.max_xref_sections or use another PDF",
                )
            self.reset(pending + base)
            self.maybe_spaces_or_comments()
            if self.current == b'x':
                # classic table followed by its trailer
                xref = self.direct_xref()
                self.maybe_spaces_or_comments()
                params = PDFParser.trailer(self).params
                stream_offset = self._prev_offset(params.get("XRefStm"), "XRefStm")
                if stream_offset is not None:
                    xref = self._hybrid_section(xref, stream_offset + base)
                if first_params is None:
                    first_params = params
                self._inherit_encryption_params(first_params, params)
            else:
                # cross-reference stream
                xref, stream = self._xref_stream_at(pending + base)
                params = stream
                if first_params is None:
                    first_params = {
                        k: stream.get(k)
                        for k in ('Size', 'Prev', 'Root', 'Encrypt', 'Info', 'ID')
                    }
                self._inherit_encryption_params(first_params, params)
            all_xrefs.append(xref)
            pending = self._prev_offset(params.get("Prev"))

        if base:
            # offsets are relative to the header (Acrobat convention)
            for xref in all_xrefs:
                for entry in xref.in_use.values():
                    entry.offset += base
        return PDFTrailer(all_xrefs, **first_params)

    @staticmethod
    def _inherit_encryption_params(newest, older):
        """ Keeps ``/Encrypt`` and ``/ID`` of an older trailer when the newest one omits them.

            The encryption of a file cannot be removed by an incremental update
            (ISO 32000-1, 7.5.6), so an update trailer without ``/Encrypt`` is read as
            unchanged encryption. The newest trailer wins whenever it has the entry.
        """
        for key in ('Encrypt', 'ID'):
            if newest.get(key) is None and older.get(key) is not None:
                newest[key] = older.get(key)

    _xref_base = 0
    _SECTION_START = re.compile(
        br'[\x00\t\n\x0c\r ]*(?:xref|\d+[\x00\t\n\x0c\r ]+\d+[\x00\t\n\x0c\r ]+obj)'
    )

    def _section_base(self, offset):
        """ Offsets are normally absolute. Files with junk before the header may use
            offsets counted from the header (the Acrobat convention): detect which one
            the ``startxref`` offset follows. """
        header = getattr(self, 'header', None)
        shift = header.offset if header is not None and header.offset else 0
        if not shift or self._SECTION_START.match(self.buffer.peek_at(offset, 64)):
            return 0
        if self._SECTION_START.match(self.buffer.peek_at(offset + shift, 64)):
            return shift
        return 0

    def _xref_stream_at(self, offset):
        self.reset(offset)
        obj = self.indirect_object()
        if not isinstance(obj.val, Stream) or obj.val.get("Type") != "XRef":
            self.on_parser_error("xref stream expected")
        return XRef.from_stream(obj.val), obj.val

    def _hybrid_section(self, table, stream_offset):
        """ A hybrid-reference section (ISO 32000-1, 7.5.8.4): the table lists the objects that
            old readers need, the cross-reference stream at ``/XRefStm`` the others (usually
            marked free in the table). Entries of the stream replace free entries of the table. """
        saved = self.get_state()
        try:
            stream_xref, _ = self._xref_stream_at(stream_offset)
        finally:
            self.set_state(saved)
        in_stream = set()
        for entries in (stream_xref.free, stream_xref.in_use, stream_xref.compressed, stream_xref.unknown):
            in_stream.update(entries)
        merged = XRef()
        in_table = set()
        for entries in (table.in_use, table.compressed, table.unknown, table.free):
            for number, entry in entries.items():
                if entry.is_free and number in in_stream:
                    continue
                in_table.add(number)
                merged.add_entry(entry)
        for entries in (stream_xref.free, stream_xref.in_use, stream_xref.compressed, stream_xref.unknown):
            for number, entry in entries.items():
                if number not in in_table:
                    merged.add_entry(entry)
        return merged

    def _prev_offset(self, value, name="Prev"):
        """ /Prev must be a non-negative integer (or missing); anything else is not an offset """
        if value is not None and (
                not isinstance(value, int) or isinstance(value, bool) or value < 0):
            self.on_parser_error("Invalid /{}: a non-negative integer offset expected".format(name))
        return value

    def trailer(self):
        """ Parses trailer represented directly

            >>> s = b'''trailer
            ... << /Size 22
            ... /Root 2 0 R
            ... /Info 1 0 R
            ... /ID [<0102AA> <0102BB>]
            ... >>'''
            >>> p = PDFParser(s, 0)
            >>> expected_params = {'Size': 22, 'Root': IndirectReference(2,0),
            ... 'Info': IndirectReference(1,0), 'ID': ['0102AA', '0102BB']}
            >>> p.trailer() == Trailer(expected_params)
            True
        """
        token = self.read(7)
        if token != b'trailer':
            self.on_parser_error("trailer expected")
        self.maybe_spaces_or_comments()
        return Trailer(self.dictionary())

    def direct_xref(self):
        """ Parses xref represented directly

            >>> s = b'''xref
            ... 0 21
            ... 0000000000 65535 f\\r
            ... 0000000016 00000 n\\r
            ... 0000000241 00000 n\\r
            ... 0000004036 00000 n\\r
            ... 0000590979 00000 n\\r
            ... 0000588331 00000 n\\r
            ... 0000004144 00000 n\\r
            ... 0000004300 00000 n\\r
            ... 0000004456 00000 n\\r
            ... 0000004611 00000 n\\r
            ... 0000004767 00000 n\\r
            ... 0000461285 00000 n\\r
            ... 0000461386 00000 n\\r
            ... 0000331344 00000 n\\r
            ... 0000331445 00000 n\\r
            ... 0000205526 00000 n\\r
            ... 0000205627 00000 n\\r
            ... 0000092926 00000 n\\r
            ... 0000093027 00000 n\\r
            ... 0000004924 00000 n\\r
            ... 0000005025 00000 n\\r
            ... trailer ...'''
            >>> PDFParser(s, 0).direct_xref()
            <XRef:free=1,in_use=20,compressed=0>

        """
        token = self.read(4)
        if token != b'xref':
            self.on_parser_error("xref expected")
        self.maybe_spaces_or_comments()
        xref = XRef()
        while self.current is not None and self.current in b'0123456789':
            first_object, n_entries = self.xref_range()
            self.eol()
            for i, (offset, gen, typ) in enumerate(self.xref_entries(n_entries)):
                xref.add_parsed_entry(first_object + i, offset, gen, typ)
        return xref

    def xref_entries(self, n_entries):
        file_position = self.buffer.fileobj.tell()
        try:
            file_size = self.buffer.fileobj.seek(0, 2)
        finally:
            self.buffer.fileobj.seek(file_position)
        available = max(0, file_size - self.buffer.position)
        if n_entries < 0 or n_entries > available // 5:
            raise ParserException("Wrong xref range")

        remaining = n_entries
        while remaining:
            state = self.get_state()
            batch_entries = min(remaining, self.xref_batch_size)
            batch_size = batch_entries * 20
            available = max(0, file_size - self.buffer.position)
            if batch_size > available:
                for _ in range(remaining):
                    yield self.xref_entry()
                return
            try:
                data = self.read(batch_size)
                for offset in range(0, len(data), 20):
                    row = data[offset:offset + 20]
                    if len(row) != 20 or row[10:11] != SP or row[16:17] != SP \
                            or row[18:20].strip() \
                            or not row[:10].isdigit() or not row[11:16].isdigit():
                        raise ValueError
                    if row[17:18] not in (b'n', b'f'):
                        raise ValueError
            except (TypeError, UnicodeDecodeError, ValueError):
                self.set_state(state)
                for _ in range(remaining):
                    yield self.xref_entry()
                return

            for offset in range(0, len(data), 20):
                row = data[offset:offset + 20]
                typ = TYPE_IN_USE if row[17:18] == b'n' else TYPE_FREE
                yield int(row[:10]), int(row[11:16]), typ
            remaining -= batch_entries

    def body_element(self):
        """
        Indirect object, startxref or trailer
        """
        if self.is_digit:
            obj = self.indirect_object()
        elif self.current == b's':
            obj = self.startxref()
        elif self.current == b't':
            obj = PDFParser.trailer(self)
        else:
            self.on_parser_error("Indirect object, startxref or trailer expected")
        return obj

    def xref_range(self):
        # read first object number
        d1 = b''
        while self.current is not None and self.current != SP:
            d1 += self.next()

        # skip space
        self.next()

        # read number of entities
        d2 = b''
        while self.current is not None and self.current not in EOL:
            d2 += self.next()

        try:
            d1, d2 = int(d1), int(d2)
        except ValueError:
            raise ParserException("Wrong xref range")

        return d1, d2

    def xref_entry(self):
        parts = []
        while len(parts) < 64 and not self.is_eol and not self.is_eof:
            parts.append(self.next())
        if len(parts) == 64 and not self.is_eol and not self.is_eof:
            raise ParserException("Xref entry is too long")
        data = b''.join(parts).strip()
        if self.is_eol:
            self.maybe_eol()
        try:
            offset, gen, flag = data.split()
            offset, gen = int(offset), int(gen)
            flag = flag.decode("ascii")
            if offset < 0 or gen < 0 or flag not in ('n', 'f'):
                raise ValueError()
        except (UnicodeDecodeError, ValueError):
            # Do not echo malformed PDF bytes into a public exception.
            raise ParserException(
                "Wrong xref entry",
                recovery_action="repair or replace the malformed PDF",
            ) from None
        return offset, gen, flag

    def seek_eof(self):
        """ sets buffer pointer to the last byte before EOF

            >>> f = b'%PDF-1.6\\nblablabla\\n%%EOF'
            >>> PDFParser(f).seek_eof()
            True

            >>> f = b'%PDF-1.6\\nblablabla\\n%%EOF '
            >>> PDFParser(f).seek_eof()
            True

            >>> f = b'%IPS-Adobe-1.3 PDF-1.6\\nblablabla\\n%%EOF\\r\\n%comment'
            >>> PDFParser(f).seek_eof()
            True

            Test missing header and one out of 1024 leading bytes

            >>> f = b'\\n%PDF-1.5\\nblablabla\\n%%EOF\\n'  +b' '*1020
            >>> PDFParser(f).seek_eof()
            Traceback (most recent call last):
            ...
            pdfreader.exceptions.ParserException: %%EOF not found


            >>> f = b'\\nblablabla'*100
            >>> PDFParser(f).seek_eof()
            Traceback (most recent call last):
            ...
            pdfreader.exceptions.ParserException: %%EOF not found
        """
        self.reset(-1024)
        distance = self.buffer.rfind(b"%%EOF", max_bytes=1024)
        if distance < 0:
            self.on_parser_error("%%EOF not found")
        marker_position = self.buffer.position - distance
        self.reset(marker_position)
        self.prev()
        return True

    def xref_offset(self):
        """ locate xref offset

            >>> f = b'%PDF-1.6\\nxref\\nblablabla\\nstartxref\\n9\\n%%EOF'
            >>> p = PDFParser(f)
            >>> p.xref_offset()
            9

            >>> from io import BytesIO
            >>> f = b'%PDF-1.6\\nxref\\nblablabla\\nstartxref\\r%comment\\n9\\n%comment\\n%%EOF'
            >>> p = PDFParser(f)
            >>> p.xref_offset()
            9

            >>> from io import BytesIO
            >>> f = b'%PDF-1.6\\nxref\\nblablabla\\r%comment\\n9\\n%comment\\n%%EOF'
            >>> p = PDFParser(f)
            >>> p.xref_offset()
            Traceback (most recent call last):
            ...
            pdfreader.exceptions.ParserException: startxref not found

        """
        self.seek_eof()
        token = b'startxref'
        distance = self.buffer.rfind(token)
        if distance < 0:
            self.on_parser_error("startxref not found")
        marker_position = self.buffer.position - distance
        self.reset(marker_position + len(token))
        self.maybe_spaces_or_comments()
        offset = self.non_negative_int()
        return offset


# `N G obj <integer> endobj`: the only shape the length fast path accepts.
_PLAIN_INTEGER_OBJECT = re.compile(
    br'(\d{1,10})[\x00\t\n\x0c\r ]+(\d{1,5})[\x00\t\n\x0c\r ]+obj'
    br'[\x00\t\n\x0c\r ]+(\d{1,18})[\x00\t\n\x0c\r ]+endobj(?![^\x00\t\n\x0c\r %/<>\[\]()])'
)
_PLAIN_INTEGER_OBJECT_WINDOW = 96
_LINE_BREAK = re.compile(br'[\r\n]+')
# the start of an indirect object, as seen by the recovery scan
_OBJECT_HEADER = re.compile(br'(\d{1,10})[\x00\t\n\x0c\r ]+(\d{1,5})[\x00\t\n\x0c\r ]+obj(?![A-Za-z])')


class RegistryPDFParser(PDFParser):

    # Brute-force scan state, see next_brute_force_object() and _stream()
    _skip_length_lookup = False  # parse the current object without resolving its /Length
    _bf_parsing = False  # an object is being parsed by a brute-force scan
    _brute_force_exhausted = False  # a scan already reached the end of the usable input
    # (num, gen) -> stream dictionaries parsed by a scan before their /Length object was seen
    _pending_lengths = None
    _PENDING_LENGTHS_LIMIT = 100000

    def __init__(
        self, fileobj, registry, security_handler=None, index_data=None, limits=None
    ):
        super(RegistryPDFParser, self).__init__(fileobj)
        self.limits = normalize_safety_limits(limits)
        self._depth_limit = self.limits.max_nesting_depth
        self._max_xref_sections = self.limits.max_xref_sections
        #: structured account of the repairs made while reading this file
        self.recovery = RecoveryReport()
        self._bf_object_count = 0
        self._limit_error = None
        self.registry = registry
        self._record_indirect_object_offsets = registry.cache_size is not None
        self.registry.set_object_loader(self.locate_object)
        self.security_handler = security_handler
        #: ids (number, generation) of indirect objects that are never encrypted (Encrypt dictionary)
        self.unencrypted_object_ids = frozenset()
        self.xref_index = {}
        self.brute_force_lookup_stack = []
        self.xref_lookup_stack = set()
        self.header = self.pdf_header()
        # a cross-reference stream with an indirect /Length may start a brute-force scan
        self.reset(self.header.offset)
        self.brute_force_state = self.get_state()
        try:
            self.trailer = self.pdf_trailer(index_data)
        except (CyclicXrefChainError, ParserLimitError):
            raise
        except (ParseException, FilterException) as error:
            self.trailer = self._recover_trailer(error)
        self.xref_index = XRef.build_lookup(self.trailer.xrefs)
        self.reset(self.header.offset)
        self.brute_force_state = self.get_state()

    _recovering = False  # the recovery scan is running
    _limit_error = None  # the ParserLimitError of a scan that went over max_objects
    _recovery_budget = 0  # bytes the recovery may still search for `endstream`
    _recovery_exhausted = False
    _RECOVERY_SCAN_LIMIT = 65536

    def _endstream_scan_limit(self):
        # While recovering, a stream whose /Length is wrong must end before the next
        # `endobj`; searching to the end of the file for every broken object is quadratic.
        if not self._recovering:
            return None
        # the total work is bounded too: a few times the size of the input
        window = min(self._RECOVERY_SCAN_LIMIT, self._recovery_budget)
        if window <= 0:
            if not self._recovery_exhausted:
                self._recovery_exhausted = True
                self.recovery.record(
                    "recovery_work_exhausted",
                    reason="damaged streams are cut short once the recovery work limit is spent",
                )
            return 0
        distance = self.buffer.find(b"endobj", max_bytes=window)
        limit = distance + 6 if distance >= 0 else window
        self._recovery_budget -= max(limit, 1)
        return limit

    def _check_object_count(self, count):
        limit = self.limits.max_objects
        if limit is not None and count > limit:
            # sticky: the object that crossed the limit is already registered, and a
            # retry of the same lookup must not succeed by finding it
            self._limit_error = ParserLimitError(
                "The file holds more than the limit of {} objects to scan.".format(limit),
                resource="max_objects",
                recovery_action="raise SafetyLimits.max_objects or use another PDF",
            )
            raise self._limit_error

    def _skip_line(self, position):
        """ Moves to the first byte after the next line break following ``position`` """
        window = self.buffer.peek_at(position, 4096)
        match = _LINE_BREAK.search(window)
        self.reset(position + (match.end() if match else max(len(window), 1)))

    def _recover_trailer(self, error):
        """ Rebuilds the cross-reference table by scanning the whole file.

            Used when the ``startxref``/``xref``/``trailer`` data cannot be followed. Every
            ``N G obj`` found is recorded (the last copy of an object wins, as in an
            incremental update); the trailer is the merge of the ``trailer`` dictionaries
            and cross-reference stream dictionaries found, newest last. When there is none
            the last document catalog (``/Type /Catalog``) becomes the root.
        """
        log.warning(
            "Cannot read the cross-reference data (%s): rebuilding it by scanning the file", error)
        entries = {}
        compressed = {}  # number -> (position of its cross-reference stream, entry)
        params = {}
        catalog = None
        # no length lookups and no nested scans: /Length is only a hint here
        skip_lookup, self._skip_length_lookup = self._skip_length_lookup, True
        outer_bf_parsing, self._bf_parsing = self._bf_parsing, True
        self._recovering = True
        size = self.buffer.fileobj.seek(0, 2)
        self._recovery_budget = self.limits.recovery_work_factor * size + (1 << 20)
        try:
            self.reset(self.header.offset)
            while True:
                self.maybe_spaces_or_comments()
                if self.is_eof:
                    break
                position = self.buffer.position
                head = self.buffer.peek_at(position, 48)
                try:
                    header = _OBJECT_HEADER.match(head)
                    if header:
                        try:
                            obj = PDFParser.indirect_object(self)
                        except ParserLimitError:
                            raise
                        except (ParseException, FilterException):
                            # keep the object (a broken one reads as null or is found by a
                            # later scan) and look for a good one on the next line
                            entries[int(header.group(1))] = (int(header.group(2)), position)
                            self._check_object_count(len(entries))
                            self._skip_line(position)
                            continue
                        entries[obj.num] = (obj.gen, position)
                        self._check_object_count(len(entries))
                        value = obj.val
                        kind = value.get("Type") if isinstance(value, (Stream, dict)) else None
                        if kind == "XRef" and isinstance(value, Stream):
                            for key in ('Size', 'Root', 'Encrypt', 'Info', 'ID'):
                                if value.get(key) is not None:
                                    params[key] = value.get(key)
                            try:
                                for number, entry in XRef.from_stream(value).compressed.items():
                                    compressed[number] = (position, entry)
                            except ParserLimitError:
                                raise
                            except (ParseException, FilterException):
                                pass
                        elif kind == "Catalog" and isinstance(value, dict):
                            catalog = IndirectReference(obj.num, obj.gen)
                        continue
                    if head.startswith(b"trailer"):
                        try:
                            found = PDFParser.trailer(self).params
                        except ParserLimitError:
                            raise
                        except (ParseException, FilterException):
                            found = None
                        if found is not None:
                            for key, value in found.items():
                                if key not in ('Prev', 'XRefStm'):
                                    params[key] = value
                            continue
                except RecursionError:
                    pass
                # not something known: continue with the next line
                self._skip_line(position)
        finally:
            self._skip_length_lookup = skip_lookup
            self._recovering = False
            self._bf_parsing = outer_bf_parsing

        if not isinstance(params.get("Root"), IndirectReference):
            if catalog is None:
                raise ParserException(
                    "The cross-reference data is damaged ({}) and the file cannot be recovered: "
                    "no trailer or document catalog was found.".format(error),
                    recovery_action="repair or replace the malformed PDF",
                ) from error
            params["Root"] = catalog
        xref = XRef()
        for number, (position, entry) in compressed.items():
            # a cross-reference stream is authoritative for the objects it moved into object
            # streams, unless a later copy of the object is in the file
            if number not in entries or entries[number][1] < position:
                entries.pop(number, None)
                xref.add_entry(entry)
        for number, (generation, offset) in entries.items():
            xref.add_parsed_entry(number, offset, generation, 'n')
        log.warning("Recovered %d objects by scanning the file", len(entries))
        self.recovery.record(
            "xref_rebuilt", reason=str(error), objects=len(entries),
            bytes_scanned=max(size - self.header.offset, 0),
        )
        return PDFTrailer([xref], **params)

    def set_security_handler(self, handler):
        """
        Sets security handler if was not set on init

        :param handler: Security handler
        :type handler: :class:`~pdfreader.securityhandler.StandardSecurityHandler`,
                       :class:`~pdfreader.securityhandler.StandardSecurityHandlerV4`,
                       :class:`~pdfreader.securityhandler.StandardSecurityHandlerV5`

        :raises ValueError: if security handler already set
        """
        if not self.security_handler:
            self.security_handler = handler
        else:
            raise ValueError("Security handler already set")

    def on_parsed_indirect_object(self, obj):
        if self._pending_lengths and isinstance(obj.val, int) and not isinstance(obj.val, bool):
            self._complete_pending_lengths(obj)
        offsets = getattr(self, '_parsed_indirect_object_offsets', (None, None))
        if self._bf_parsing and self._superseded_by_xref(obj, offsets[0]):
            return
        if not self._record_indirect_object_offsets:
            offsets = (None, None)
        self.registry.register(
            obj, b_offset=offsets[0], e_offset=offsets[1]
        )

    def _superseded_by_xref(self, obj, begin):
        """Tell whether a brute-force scan found a copy that the xref table replaced.

        A scan meets every revision of an object that an incremental update has
        rewritten, oldest first, and the registry keeps the first copy it sees. When
        the cross-reference entry of the object points elsewhere (or into an object
        stream), the entry is authoritative: the copy at that place is loaded
        instead, so the result does not depend on whether, and when, a scan ran.
        A scanned copy is only used when the entry cannot be followed.

        :return: ``True`` when the registry holds the xref-effective object and the
                 scanned copy must be ignored.
        """
        num, gen = obj.num, obj.gen
        xre = self.xref_index.get(num)
        if xre is None or self.registry.is_registered(num, gen):
            return False
        if xre.is_in_use:
            if xre.generation != gen or xre.offset == begin:
                return False
        elif not (xre.is_compressed and gen == 0):
            return False
        if (num, gen) in self.xref_lookup_stack:
            # The xref-effective copy is being loaded right now (for example its
            # stream /Length started this scan) and registers itself when done.
            return True
        saved_state = self.get_state()
        saved_offsets = getattr(self, '_parsed_indirect_object_offsets', None)
        try:
            self.locate_object_by_xref(num, gen)
        finally:
            self.set_state(saved_state)
            if saved_offsets is not None:
                self._parsed_indirect_object_offsets = saved_offsets
        return self.registry.is_registered(num, gen)

    def decrypt_indirect_object_if_necessary(self, obj):
        handler = self.security_handler
        if not handler or obj.id in self.unencrypted_object_ids:
            return obj
        value = obj.val
        if isinstance(value, (String, Stream, HexString)):
            res = handler.decrypt(obj)
            if not isinstance(res, IndirectObject):
                # handlers return the bare decrypted String for string objects
                res = IndirectObject(obj.num, obj.gen, res)
            if isinstance(value, Stream) and value.dictionary.get("Type") != "XRef":
                self._decrypt_nested_strings(handler, obj, value.dictionary)
            return res
        if isinstance(value, (dict, list)):
            self._decrypt_nested_strings(handler, obj, value)
        return obj

    @staticmethod
    def _is_signature_dictionary(value):
        """ Signature dictionaries (ISO 32000-1, 12.8.1) may omit /Type, so /ByteRange counts too """
        return isinstance(value, dict) and (
            value.get("Type") in ("Sig", "DocTimeStamp") or "ByteRange" in value
        )

    def _decrypt_nested_strings(self, handler, obj, container):
        """ Decrypts, in place, strings nested in dictionaries and arrays of an indirect object
            with the key of that object (ISO 32000-1, 7.6.1). The /Contents of a signature
            dictionary is not encrypted. Undecryptable strings stay unchanged.
            Decrypted strings are always bytes (:class:`String`), also for hex string input.
        """
        stack = [container]
        while stack:
            current = stack.pop()
            items = current.items() if isinstance(current, dict) else enumerate(current)
            skip_contents = self._is_signature_dictionary(current)
            for key, item in list(items):
                if isinstance(item, (String, HexString)):
                    if skip_contents and key == "Contents":
                        continue
                    try:
                        current[key] = handler.decrypt(IndirectObject(obj.num, obj.gen, item))
                    except EncryptionException:
                        log.debug("Cannot decrypt a string nested in object %s, left unchanged", obj.id)
                elif isinstance(item, (dict, list)):
                    stack.append(item)

    def locate_object_in_registry(self, num, gen):
        """ locate in registry """
        if self.registry.is_registered(num, gen):
            return self.registry.get(num, gen)

    def locate_object_by_xref(self, num, gen):
        """ Locate by xref """
        key = (num, gen)
        if key in self.xref_lookup_stack:
            return self.registry.get(num, gen)

        xre = self.xref_index.get(num)
        if xre is None or xre.is_free or xre.is_unknown or xre.generation != gen:
            return self.registry.get(num, gen)

        self.xref_lookup_stack.add(key)
        bf_parsing, self._bf_parsing = self._bf_parsing, False
        try:
            if xre.is_in_use:
                try:
                    self.reset(xre.offset)
                    self.indirect_object()
                except ParserLimitError:
                    raise
                except ParserException:
                    pass
            elif xre.is_compressed and xre.object_stream_number != num:
                # Avoid infinite loops when compressed object is not listed on xref.
                # See https://github.com/maxpmaxp/pdfreader/issues/16
                object_stream_entry = self.xref_index.get(
                    xre.object_stream_number)
                object_stream_generation = object_stream_entry.generation \
                    if object_stream_entry is not None else 0
                self.locate_object(
                    xre.object_stream_number, object_stream_generation)
        finally:
            self._bf_parsing = bf_parsing
            self.xref_lookup_stack.remove(key)

        return self.registry.get(num, gen)

    def locate_object_by_registry_offset(self, num, gen):
        """Reload a previously scanned object without restarting brute force."""
        offsets = self.registry.indirect_object_offsets.get((num, gen))
        if offsets is None or offsets[0] is None:
            return None

        saved_state = self.get_state()
        bf_parsing, self._bf_parsing = self._bf_parsing, False
        try:
            self.reset(offsets[0])
            self.indirect_object()
        except ParserLimitError:
            raise
        except ParserException:
            return None
        finally:
            self._bf_parsing = bf_parsing
            self.set_state(saved_state)
        return self.registry.get(num, gen)


    def _locate_known_object(self, num, gen):
        """Looks the object up without brute force: tombstones, registry, xref, recorded offsets.

        :return: ``(True, object)`` when the lookup is conclusive, ``(False, None)`` otherwise.
        """
        xre = self.xref_index.get(num)
        if xre is not None and xre.is_unknown:
            return True, null
        shadows_older = xre is not None and getattr(
            xre, '_shadows_older_revision', False
        )
        tombstone = xre is not None and (
            xre.is_free or xre.is_unknown or xre.generation != gen
        )
        if shadows_older and tombstone:
            return True, null

        # locate in registry
        obj = self.locate_object_in_registry(num, gen)
        if self.registry.is_registered(num, gen):
            return True, obj

        obj = self.locate_object_by_xref(num, gen)
        if self.registry.is_registered(num, gen):
            return True, obj

        obj = self.locate_object_by_registry_offset(num, gen)
        if self.registry.is_registered(num, gen):
            return True, obj

        return False, None

    def locate_object(self, num, gen):
        """
        Locates an object by it's number and generation.

        Objects lookup order:
          #. Known objects in registry (located before)
          #. XRef tables lookups
          #. Brute-force reading objects one by one from file start

        :param num: object number
        :type num: int

        :param gen: object generation
        :type gen: int

        :return: instance of one of supported PDF types (incl. null object) if found, null object otherwise.
                 Doesn't resolve indirect references.
        """
        if self._limit_error is not None:
            raise self._limit_error
        found, obj = self._locate_known_object(num, gen)
        if found:
            return obj
        if self._brute_force_exhausted:
            # A previous scan reached the end of the usable input and registered
            # every object it could parse, so a scan would find nothing new.
            self.registry.register(IndirectObject(num, gen, null))
            self.recovery.record(
                "object_missing", reason="object not found by an earlier scan",
                object_ref=(num, gen))
            return null

        while not self.registry.is_registered(num, gen):
            if (num, gen) in self.brute_force_lookup_stack:
                raise BruteForceRecursion((num, gen))
            try:
                self.brute_force_lookup_stack.append((num, gen))
                _ = self.next_brute_force_object()
                # A newly discovered object stream may now index the requested
                # compressed object without eagerly registering its siblings.
                self.registry.get(num, gen)
            except ParserLimitError:
                raise
            except ParserException as error:
                # treat not-found objects as nulls
                logging.exception("!!!Failed to locate {} {}: assuming null".format(num, gen))
                self.recovery.record(
                    "object_missing", reason=str(error), object_ref=(num, gen))
                if len(self.brute_force_lookup_stack) == 1:
                    self._brute_force_exhausted = True
                self.registry.register(IndirectObject(num, gen, null))
                break
            finally:
                self.brute_force_lookup_stack.pop()

        obj = self.registry.get(num, gen)
        return obj

    def next_brute_force_object(self):
        """ Brute-force object location.

            Normally this shouldn't be done as all necessary objects must be listed on Xref.
            However real life PDFs may contain references to objects not listed on Xref.
            For example Streams having /Lenth as reference to an indirect object
            which comes right after the stream.
            See https://stackoverflow.com/questions/50325459/how-to-parse-a-binary-pdf-stream-of-unknown-length/50334477#50334477
            And sample PDFUA-Reference-09_(English-invoice).pdf attached to:
            https://github.com/maxpmaxp/pdfreader/issues/41
        """
        cursor = self.brute_force_state
        # Objects whose /Length points at a not yet scanned object. Each one is
        # parked together with the (num, gen) it awaits and retried as soon as
        # that object has been scanned (or once the input has ended), so every
        # object is parsed a bounded number of times however far away the
        # length object is.
        parked = {}  # start position -> (state, awaited)
        waiting = {}  # awaited (num, gen) -> start positions
        retry = []  # (state, start) pairs ready to be parsed again
        no_progress = set()  # starts that are parsed with the length lookup disabled
        ended = False
        obj = None
        while True:
            if retry:
                bf_state, start = retry.pop()
                scanning = False
            elif not ended:
                bf_state, start = cursor, None
                scanning = True
            elif parked:
                # Input ended: the awaited objects do not exist. Parse what is
                # left without length lookups.
                for start, (state, _) in parked.items():
                    no_progress.add(start)
                    retry.append((state, start))
                parked.clear()
                waiting.clear()
                continue
            else:
                break
            self.set_state(bf_state)
            self.maybe_spaces_or_comments()
            if scanning:
                start = self.buffer.position
            self._skip_length_lookup = start in no_progress
            outer_bf_parsing, self._bf_parsing = self._bf_parsing, True
            try:
                obj = self.body_element()  # can be either indirect object, startxref or trailer
            except BruteForceRecursion as recursion:
                awaited = recursion.awaited
                if start in no_progress:
                    # Hard progress guard: the length lookup was already disabled,
                    # so this object is given up instead of being retried again.
                    continue
                if awaited is None or self.registry.is_registered(*awaited):
                    # Waiting would not help: parse the object once more without
                    # resolving its length.
                    no_progress.add(start)
                    retry.append((bf_state, start))
                    continue
                if scanning:
                    try:
                        self.skip_until_next_indirect_object()
                    except ParserException:
                        # Nothing left to scan after this object: stop waiting.
                        no_progress.add(start)
                        retry.append((bf_state, start))
                        ended = True
                        continue
                    cursor = self.get_state()
                parked[start] = (bf_state, awaited)
                waiting.setdefault(awaited, []).append(start)
            except ParserLimitError:
                raise
            except ParserException:
                if not scanning:
                    continue
                if not parked:
                    raise
                # The scan ran out of parsable objects while earlier ones are
                # still waiting for theirs: go back and finish those.
                ended = True
            else:
                if scanning:
                    cursor = self.get_state()
                if isinstance(obj, IndirectObject):
                    # every object is counted when it completes: once, as a parked
                    # object only completes in a retry
                    self._bf_object_count += 1
                    self.recovery.scanned(1, offset=start, object_ref=(obj.num, obj.gen))
                    self._check_object_count(self._bf_object_count)
                key = (getattr(obj, 'num', None), getattr(obj, 'gen', None))
                for ready in waiting.pop(key, ()):
                    retry.append((parked.pop(ready)[0], ready))
                if scanning and not parked and not retry:
                    break
            finally:
                self._skip_length_lookup = False
                self._bf_parsing = outer_bf_parsing

        self.brute_force_state = cursor  # save state for the next BF
        return obj

    def locate_backwards_from_trailer(self, num, gen):
        """ Locates object backwards starting from trailer.
        """
        saved_state = self.get_state()
        try:
            self.reset(self.xref_offset())

            expected_obj = "{} {} obj".format(num, gen).encode()
            chunk_len = len(expected_obj)
            obj_header = self.read(chunk_len)

            try:
                while obj_header != expected_obj:
                    self.skip_backwards_until(b"endobj")
                    self.skip_backwards_until(b"endobj")
                    self.read(6)
                    self.maybe_spaces_or_comments()
                    obj_header = self.read(chunk_len)
                    if len(obj_header) < chunk_len:
                        return
            except TypeError:
                # Issue 135: https://github.com/maxpmaxp/pdfreader/issues/135
                logging.debug("Failed to locate backwards from trailer")
                return

            self.read_backward(chunk_len)
            obj = self.indirect_object()
            self.registry.register(obj)
            return obj.val
        finally:
            # Leave the parser where it was on every exit path.
            self.set_state(saved_state)

    def skip_until_next_indirect_object(self):
        """ This method is just an attempt to locate end of the current object, and may get broken by some
            specific example. Makes sense for brute-force objects lookup only
        """
        if not self.buffer.skip_until(b"endobj"):
            self.on_parser_error("endobj expected")
        self.maybe_spaces_or_comments()

    def skip_backwards_until(self, s):
        self.prev()
        if not self.buffer.skip_backwards_until(s):
            raise TypeError("{} not found".format(s))

    def skip_until_prev_indirect_object(self):
        """ This method is just an attempt to locate end of the current object, and may get broken by some
            specific example. Makes sense for brute-force objetcs lookup only
        """
        self.prev()
        if not self.buffer.skip_backwards_until(b"endobj"):
            raise TypeError("endobj not found")
        self.read(6)
        self.maybe_spaces_or_comments()

    def _plain_integer_object(self, num, gen):
        """
        Reads the value of a plain ``N G obj <integer> endobj`` object without parsing it.

        This is the cheap path for ``/Length n g R``. It only looks at the bytes found at the
        offset of the effective xref entry. The integer is registered exactly like the full
        parser would (same object, same recorded offsets when offsets are tracked): registration
        keeps the first copy of an object, so skipping it would let a later brute-force scan
        register a stale or fake copy of the object ahead of the xref-effective one.
        The parser position and the xref lookup stack stay untouched. It follows the same
        xref rules as :meth:`locate_object` and gives up (returns ``None``) on anything else:
        no usable in-use entry (free, unknown, compressed, other generation), an object
        already known to the registry, a header that does not match the reference, a value
        that is not a plain non-negative integer (negative, real, reference, ...), a missing
        ``endobj`` or an offset outside of the input. The caller then resolves the reference
        with the full :meth:`locate_object` machinery.
        Integers are never encrypted, so no security handler is involved.
        """
        xre = self.xref_index.get(num)
        if xre is None or not xre.is_in_use or xre.generation != gen:
            return None
        if self.registry.is_registered(num, gen):
            return None
        data = self.buffer.peek_at(xre.offset, _PLAIN_INTEGER_OBJECT_WINDOW)
        match = _PLAIN_INTEGER_OBJECT.match(data)
        if match is None or int(match.group(1)) != num or int(match.group(2)) != gen:
            return None
        value = int(match.group(3))
        begin, end = (xre.offset, xre.offset + match.end()) if self._record_indirect_object_offsets \
            else (None, None)
        self.registry.register(IndirectObject(num, gen, value), b_offset=begin, e_offset=end)
        return value

    @staticmethod
    def _set_resolved_length(d, value):
        # Only an integer replaces the reference. Anything else (null, a name, a
        # stream, another reference...) is unusable as a length and would only
        # nest arbitrary objects inside the stream dictionary.
        if isinstance(value, int):
            d['Length'] = value

    def _stream(self, d):
        declared = d.get('Length')
        length = declared
        awaiting_length_object = False
        if isinstance(length, IndirectReference):
            if not self._skip_length_lookup:
                try:
                    value = self._plain_integer_object(length.num, length.gen)
                except Exception:  # any surprise: use the full lookup
                    value = None
                if value is not None:
                    self.record_boundary_scan('length_fast_path')
                    d['Length'] = value
                    return super(RegistryPDFParser, self)._stream(d, declared)
                self.record_boundary_scan('length_full_lookup')
            # Stream length may come as an indirect object.
            # See https://stackoverflow.com/questions/50325459/how-to-parse-a-binary-pdf-stream-of-unknown-length/50334477#50334477
            # And also https://github.com/maxpmaxp/pdfreader/issues/34 where an example is.
            #
            # /Length is only a hint, so a length that cannot be resolved must not
            # fail the stream: the declared reference is kept and the data is
            # located by scanning for `endstream`.
            buffer_state = self.get_state()
            try:
                if self._bf_parsing:
                    # Parsing inside a brute-force scan: never start a nested scan
                    # (that re-parses the rest of the file once per stream). Use what
                    # is known; otherwise let the scan defer this object until the
                    # length object has been scanned, or give up on the lookup.
                    try:
                        found, value = self._locate_known_object(length.num, length.gen)
                    except BruteForceRecursion:
                        # A nested stream length leads back to an object being
                        # located by the running scan. Only a scan that may wait
                        # can pass this up; otherwise the length stays unresolved.
                        if not self._skip_length_lookup:
                            raise
                        found, value = True, None
                    if found:
                        self._set_resolved_length(d, value)
                    else:
                        awaiting_length_object = True
                        if not self._skip_length_lookup:
                            raise BruteForceRecursion((length.num, length.gen))
                else:
                    self._set_resolved_length(d, self.locate_object(length.num, length.gen))
            except ParserLimitError:
                raise
            except (ParseException, RecursionError):
                logging.debug("Cannot resolve stream length {} {} R: scanning for endstream".format(
                    length.num, length.gen))
            finally:
                self.set_state(buffer_state)
        result = super(RegistryPDFParser, self)._stream(d, declared)
        if awaiting_length_object:
            self._await_length_object(declared, d)
        return result

    def _await_length_object(self, reference, d):
        """Remembers a stream dictionary whose /Length object has not been scanned yet.

        When the scan reaches that object later and it is an integer, the dictionary
        entry is completed (see :meth:`on_parsed_indirect_object`), so ``/Length`` ends up
        the same as when the object had been known in the first place.
        """
        if self._pending_lengths is None:
            self._pending_lengths = {}
        elif len(self._pending_lengths) >= self._PENDING_LENGTHS_LIMIT:
            return
        self._pending_lengths.setdefault((reference.num, reference.gen), []).append(d)

    def _complete_pending_lengths(self, obj):
        pending = self._pending_lengths.pop((obj.num, obj.gen), ())
        for d in pending:
            if isinstance(d.get('Length'), IndirectReference):
                d['Length'] = obj.val

    def indirect_object(self):
        begin_offset = self.buffer.position
        obj = super(RegistryPDFParser, self).indirect_object()
        end_offset = self.buffer.position
        obj = self.decrypt_indirect_object_if_necessary(obj)
        # handle all known indirect objects
        self._parsed_indirect_object_offsets = (begin_offset, end_offset)
        try:
            self.on_parsed_indirect_object(obj)
        finally:
            del self._parsed_indirect_object_offsets
        return obj


if __name__ == "__main__":
    import doctest
    doctest.testmod()
