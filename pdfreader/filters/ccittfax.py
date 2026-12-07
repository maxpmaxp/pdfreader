# Derived from https://github.com/euske/pdfminer/blob/master/pdfminer/ccitt.py
# (MIT License, Copyright Yusuke Shinyama; the notice is in THIRD-PARTY-NOTICES)

# CCITT Fax decoder
#
# Uncompressed mode is decoded for Group 4 data (T.6, Table 4) but is rare
# and tested with synthetic data only.
#
#  cf.
#   ITU-T Recommendation T.4
#     "Standardization of Group 3 facsimile terminals for document transmission"
#   ITU-T Recommendation T.6
#     "FACSIMILE CODING SCHEMES AND CODING CONTROL FUNCTIONS FOR GROUP 4 FACSIMILE APPARATUS"
#
# How the decoder works
#
# A row is kept as the list of its changing elements: the columns where the
# colour changes, starting from an imaginary white pixel before column 0. The
# reference row of the two-dimensional modes is therefore already the list
# that b1 and b2 are looked up in (with a bisection), and a decoded row is
# turned into pixels only when it is packed into the output.
#
# Code words are not read bit by bit. A window of the next 10 or 13 bits is
# looked up in a table that gives the run length or the coding mode and the
# length of the code word. The tables are built when the first stream is
# decoded.
#
# The fast loops stop and hand over to a bit-by-bit reader (``_slow_*`` and
# ``_read_code``) for everything that is rare or needs the exact end of the data:
# the last few bytes of the stream, a code word that is not in a table, the
# uncompressed and extension modes and the end-of-block code, a vertical mode
# that points left of the current position, and any row that does not fit
# in its columns. The reader is the reference of the semantics: truncated data
# ends the decoding silently in Group 4 and is an error in Group 3, and a
# code that cannot be continued is reported at the bit that shows it.

import bisect
import logging
import re
from itertools import cycle
from operator import mul, sub
log = logging.getLogger(__name__)

filter_names = ('CCITTFaxDecode', 'CCF')

# Resource limits. Columns and Rows come from the (untrusted) stream
# dictionary and one coded row can be as small as a single bit, so the output
# size is bounded explicitly: at most MAX_COLUMNS columns, MAX_ROWS rows and
# MAX_PIXELS pixels (128 MiB packed). A 600 dpi A0 sheet is about 19866 x
# 28087 (558 million pixels) so it fits; the limits are several times larger
# than any real fax or scan page in columns and rows. They are checked before
# a row is packed and added to the output, and the width before anything is
# allocated for it.
MAX_COLUMNS = 1 << 17
MAX_ROWS = 1 << 20
MAX_PIXELS = 1 << 30

# Code words of the run lengths 0..63 (terminating) and 64..1728 (make-up),
# ITU-T T.4 tables 2 and 3, and of the make-up codes 1792..2560 that both
# colours share.
_WHITE_TERMINATING = """
    00110101 000111 0111 1000 1011 1100 1110 1111 10011 10100 00111 01000
    001000 000011 110100 110101 101010 101011 0100111 0001100 0001000
    0010111 0000011 0000100 0101000 0101011 0010011 0100100 0011000
    00000010 00000011 00011010 00011011 00010010 00010011 00010100
    00010101 00010110 00010111 00101000 00101001 00101010 00101011
    00101100 00101101 00000100 00000101 00001010 00001011 01010010
    01010011 01010100 01010101 00100100 00100101 01011000 01011001
    01011010 01011011 01001010 01001011 00110010 00110011 00110100
""".split()
_WHITE_MAKEUP = """
    11011 10010 010111 0110111 00110110 00110111 01100100 01100101
    01101000 01100111 011001100 011001101 011010010 011010011 011010100
    011010101 011010110 011010111 011011000 011011001 011011010 011011011
    010011000 010011001 010011010 011000 010011011
""".split()
_BLACK_TERMINATING = """
    0000110111 010 11 10 011 0011 0010 00011 000101 000100 0000100 0000101
    0000111 00000100 00000111 000011000 0000010111 0000011000 0000001000
    00001100111 00001101000 00001101100 00000110111 00000101000
    00000010111 00000011000 000011001010 000011001011 000011001100
    000011001101 000001101000 000001101001 000001101010 000001101011
    000011010010 000011010011 000011010100 000011010101 000011010110
    000011010111 000001101100 000001101101 000011011010 000011011011
    000001010100 000001010101 000001010110 000001010111 000001100100
    000001100101 000001010010 000001010011 000000100100 000000110111
    000000111000 000000100111 000000101000 000001011000 000001011001
    000000101011 000000101100 000001011010 000001100110 000001100111
""".split()
_BLACK_MAKEUP = """
    0000001111 000011001000 000011001001 000001011011 000000110011
    000000110100 000000110101 0000001101100 0000001101101 0000001001010
    0000001001011 0000001001100 0000001001101 0000001110010 0000001110011
    0000001110100 0000001110101 0000001110110 0000001110111 0000001010010
    0000001010011 0000001010100 0000001010101 0000001011010 0000001011011
    0000001100100 0000001100101
""".split()
_EXTENDED_MAKEUP = """
    00000001000 00000001100 00000001101 000000010010 000000010011
    000000010100 000000010101 000000010110 000000010111 000000011100
    000000011101 000000011110 000000011111
""".split()

# Coding modes (T.6, table 1): vertical offsets, 'p' pass, 'h' horizontal,
# 'u' the uncompressed mode extension, 'x1'..'x7' other extensions and 'e' the
# end-of-block code (two EOLs).
_MODE_CODES = (
    ('1', 0), ('011', 1), ('010', -1), ('001', 'h'), ('0001', 'p'),
    ('000011', 2), ('000010', -2), ('0000011', 3), ('0000010', -3),
    ('0000001111', 'u'),
) + tuple(
    ('0000001' + format(number, '03b'), 'x' + str(number + 1))
    for number in range(7)
) + (('000000000001000000000001', 'e'),)

# Uncompressed mode (T.6, table 4): the pixels spelt out as they are, a run of
# up to four white pixels and a black one, or five white pixels as 000001; and
# the exit codes 0000001T .. 00000000001T whose extra zeros are white pixels
# and whose tag bit T is the colour of the run that follows. A value is the
# tag (None for pixels) and the pixels as a string of 0 (white) and 1 (black).
_UNCOMPRESSED_CODES = (
    ('1', (None, '1')), ('01', (None, '01')), ('001', (None, '001')),
    ('0001', (None, '0001')), ('00001', (None, '00001')),
    ('000001', (None, '00000')),
) + tuple(
    ('0' * (6 + extra) + '1' + tag, (int(tag), '0' * extra))
    for extra in range(5) for tag in '01'
)

_MODE_WINDOW = 10
_RUN_WINDOW = 13

# Kinds of mode in the mode table: 0..6 the vertical offsets -3..3 and
_PASS = 7
_HORIZONTAL = 8

_tables_cache = []


class _Tables(object):
    """Lookup tables, built on first use (about a millisecond)."""

    def __init__(self):
        run_codes = {}
        for number, bits in enumerate(_EXTENDED_MAKEUP):
            run_codes[bits] = 1792 + 64 * number
        white, black = dict(run_codes), dict(run_codes)
        for table, terminating, makeup in (
                (white, _WHITE_TERMINATING, _WHITE_MAKEUP),
                (black, _BLACK_TERMINATING, _BLACK_MAKEUP)):
            for run, bits in enumerate(terminating):
                table[bits] = run
            for number, bits in enumerate(makeup):
                table[bits] = 64 * (number + 1)
        self.white = self._window(white, _RUN_WINDOW)
        self.black = self._window(black, _RUN_WINDOW)
        modes = {}
        for bits, value in _MODE_CODES:
            if len(bits) <= _MODE_WINDOW:
                if value == 'p':
                    modes[bits] = _PASS
                elif value == 'h':
                    modes[bits] = _HORIZONTAL
                elif not isinstance(value, str):
                    modes[bits] = value + 3
        self.mode = self._window(modes, _MODE_WINDOW)
        self.reader = {
            'mode': self._tree(_MODE_CODES),
            'white': self._tree(
                [(bits, run) for bits, run in white.items()]),
            'black': self._tree(
                [(bits, run) for bits, run in black.items()]),
            'uncompressed': self._tree(_UNCOMPRESSED_CODES),
        }

    @staticmethod
    def _window(codes, window):
        """A table indexed by the next ``window`` bits: ``value << 4 | length``
        of the code word they start with, 0 when no code word does. The kind
        of a mode (0 is a valid value) is stored as ``kind << 4 | length``
        too, so every real entry is non-zero."""
        table = [0] * (1 << window)
        for bits, value in codes.items():
            length = len(bits)
            low = int(bits, 2) << (window - length)
            count = 1 << (window - length)
            table[low:low + count] = [(value << 4) | length] * count
        return table

    @staticmethod
    def _tree(codes):
        """Code words as ``(leaves, prefixes)`` for the bit-by-bit reader. A
        position in the code is a number: a leading 1 followed by its bits."""
        leaves = {}
        prefixes = set()
        for bits, value in codes:
            leaves[int('1' + bits, 2)] = value
            for length in range(len(bits)):
                prefixes.add(int('1' + bits[:length], 2))
        return leaves, prefixes


def _tables():
    if not _tables_cache:
        _tables_cache.append(_Tables())
    return _tables_cache[0]


_END = object()   # the data ended inside a code word
_BAD = object()   # the bits read cannot be continued to any code word


def _read_code(tree, data, pos, nbits):
    """Read one code word of ``tree`` from bit ``pos`` of ``data``, a bit at a time.

    Returns ``(value, position after the code)``. The value is ``_BAD`` when
    the bits cannot be continued to a code word (the position is after the bit
    that shows it) and ``_END`` when the data ends first.
    """
    leaves, prefixes = tree
    node = 1
    while pos < nbits:
        node = (node << 1) | ((data[pos >> 3] >> (7 - (pos & 7))) & 1)
        pos += 1
        if node in leaves:
            return leaves[node], pos
        if node not in prefixes:
            return _BAD, pos
    return _END, pos


# translation tables from pixel values 0 (black) and 1 (white) to the digits 0 and 1
_WHITE_AS_1 = bytes(bytearray([48, 49]) + bytearray(254))
_BLACK_AS_1 = bytes(bytearray([49, 48]) + bytearray(254))

_NONZERO_BYTE = re.compile(b'[^\x00]')


def _next_set_bit(data, pos):
    """Position of the first 1 bit at or after bit ``pos``, -1 if none."""
    index = pos >> 3
    if index >= len(data):
        return -1
    byte = data[index] & (255 >> (pos & 7))
    if byte:
        return (index << 3) + 8 - byte.bit_length()
    found = _NONZERO_BYTE.search(data, index + 1)
    if found is None:
        return -1
    index = found.start()
    return (index << 3) + 8 - data[index].bit_length()


def _changes_of(line):
    """Changing elements of a row of pixels (0 black, 1 white)."""
    data = bytes(line)
    changes = []
    start = data.find(0)
    while start >= 0:
        changes.append(start)
        end = data.find(1, start)
        if end < 0:
            break
        changes.append(end)
        start = data.find(0, end)
    return changes


def _paint(changes, last, start, end, colour):
    """Record that columns start..end-1 have ``colour`` (0 black, 1 white) in
    the changing elements of a row; returns the colour of the last pixel."""
    if start < end:
        if colour != last:
            changes.append(start)
        return colour
    return last


def _find_b(reference, a0, colour):
    """b1 and b2 for a0 and the colour being coded (T.4, 4.2.1.3.1).

    ``reference`` is -1, the changing elements of the reference row and three
    elements at the width, so that no bound is checked; the index of b1 is odd
    for white and even for black.
    """
    index = bisect.bisect_right(reference, a0)
    if (index & 1) != colour:
        index += 1
    return reference[index], reference[index + 1]


class _RowOutput(object):
    """Packs rows, given as their changing elements, into the output bytes."""

    _ones = None

    def _prepare(self):
        """Buffers for one row. The product is the first use of the width
        that fails for a width that is not an integer."""
        if self._ones is not None:
            return
        width = self.width
        self._ones = b'\x01' * width
        self._pad = b'0' * (-width % 8)
        self._digits = (b'0', b'1') if self.reversed else (b'1', b'0')
        self._blank_row = None
        self._last_changes = None
        self._last_row = None

    def _pack_line(self, line):
        """Pack a row of pixels (0 black, 1 white)."""
        text = line.translate(
            _BLACK_AS_1 if self.reversed else _WHITE_AS_1) + self._pad
        return int(text, 2).to_bytes(len(text) >> 3, 'big')

    def _pack(self, changes):
        if not changes:
            if self._blank_row is None:
                self._blank_row = self._pack_line(bytearray(self._ones))
            return self._blank_row
        if changes == self._last_changes:
            return self._last_row
        # the lengths of the runs, white first: the pixels as text, 1 or 0 each
        runs = map(sub, changes + [self.width], [0] + changes)
        text = b''.join(map(mul, cycle(self._digits), runs)) + self._pad
        row = int(text, 2).to_bytes(len(text) >> 3, 'big')
        self._last_changes = changes[:]
        self._last_row = row
        return row

    def _check_size(self):
        if MAX_ROWS <= self._y or MAX_PIXELS < self.width * (self._y + 1):
            raise CCITTG4Parser.InvalidData("CCITT image is too large")

    def output_line(self, y, changes):
        """Add row ``y``, given as its changing elements, to the output."""
        self._rows.extend(self._pack(changes))

    def close(self):
        return bytes(self._rows)


##  CCITTG4Parser
##
class CCITTG4Parser(_RowOutput):
    """Group 4 (T.6) decoder: ``feedbytes()`` the whole stream, then ``close()``."""

    class InvalidData(Exception):
        pass

    def __init__(self, width, bytealign=False, rows=0, reversed=False):
        if not 0 < width <= MAX_COLUMNS:
            raise self.InvalidData(
                "Unsupported CCITT image width {}".format(width))
        self.width = width
        self.bytealign = bytealign
        self.rows = rows if rows and 0 < rows else 0
        self.reversed = reversed
        self._rows = bytearray()
        self._prepare()
        self.reset()

    def reset(self):
        self._y = 0
        self._ref = [-1] + [self.width] * 3
        self._buf = b''
        self._nbits = 0

    def feedbytes(self, data):
        """Decode ``data``, the complete stream. Whatever follows the
        end-of-block code, a row that is not complete and a code word that is
        cut off at the end of the data are ignored."""
        data = bytes(data)
        nbytes = len(data)
        self._buf = buf = data
        self._nbits = nbytes * 8
        if nbytes < 8:
            # too short for the table loop: everything is read bit by bit
            pos = 0
            while 0 <= pos < self._nbits:
                pos = self._slow(pos, -1, 1, [], 1)
            return
        tables = _tables()
        mode = tables.mode
        white = tables.white
        black = tables.black
        width = self.width
        rows = self.rows
        bytealign = self.bytealign
        max_rows = MAX_ROWS
        max_pixels = MAX_PIXELS
        from_bytes = int.from_bytes
        output_line = self.output_line
        sentinels = (width, width, width)
        ref = self._ref
        y = self._y
        pos = 0
        # The state of a row: a0 is the position of the last changing element
        # of the coding row (-1 before the first), color the colour being coded
        # (1 white, 0 black), cur the changing elements so far and last the
        # colour of the last pixel painted. i is the index in ref of b1, ref
        # being [-1], the changing elements of the reference row and three
        # elements at the width: b1 and b2 are ref[i] and ref[i + 1], and i is
        # odd for white and even for black.
        # The reader holds the next bits in acc: sh + 10 of them, so that the
        # next ten are acc >> sh & 1023.
        while True:
            cur = []
            last = 1
            a0 = -1
            color = 1
            i = 1
            rollback = 0
            p = pos >> 3
            if p + 8 <= nbytes:
                acc = from_bytes(buf[p:p + 8], 'big')
                sh = 54 - (pos & 7)
                p += 8
                while True:
                    if sh < 22:
                        if p + 8 > nbytes:
                            break
                        acc = (((acc & ((1 << (sh + 10)) - 1)) << 64) |
                               from_bytes(buf[p:p + 8], 'big'))
                        sh += 64
                        p += 8
                    e = mode[(acc >> sh) & 1023]
                    if e == 49:
                        # vertical mode, b1
                        x1 = ref[i]
                        if color != last:
                            cur.append(a0)
                            last = color
                        sh -= 1
                        a0 = x1
                        color ^= 1
                        i += 1
                    elif not e:
                        break
                    elif e < 112:
                        # vertical mode, b1 + e >> 4 - 3
                        x1 = ref[i] + (e >> 4) - 3
                        if x1 > width:
                            x1 = width
                        elif x1 < 0:
                            x1 = 0
                        if x1 > a0:
                            if color != last:
                                cur.append(a0)
                                last = color
                        elif x1 < a0:
                            break
                        sh -= e & 15
                        a0 = x1
                        color ^= 1
                        if x1 < width:
                            if x1 < ref[i]:
                                if ref[i - 1] > x1:
                                    i -= 1
                                else:
                                    i += 1
                            else:
                                i += 1
                                while ref[i] <= x1:
                                    i += 2
                    elif e < 128:
                        # pass mode: up to b2
                        x1 = ref[i + 1]
                        if color != last:
                            cur.append(a0)
                            last = color
                        sh -= 4
                        a0 = x1
                        i += 2
                    else:
                        # horizontal mode: two runs, the first of the colour
                        # being coded; a run of 64 or more continues in the
                        # next code word
                        n1 = -1
                        after = sh - 3
                        e1 = (white if color else black)[
                            (acc >> (after - 3)) & 8191]
                        if e1 and e1 < 1024:
                            after -= e1 & 15
                            e2 = (black if color else white)[
                                (acc >> (after - 3)) & 8191]
                            if e2 and e2 < 1024:
                                sh = after - (e2 & 15)
                                n1 = e1 >> 4
                                n2 = e2 >> 4
                        if n1 < 0:
                            sh -= 3
                            used = 3
                            runs = [0, 0]
                            for which in (0, 1):
                                table = white if (color ^ which) else black
                                total = 0
                                while True:
                                    if sh < 6:
                                        if p + 8 > nbytes:
                                            rollback = used
                                            break
                                        acc = (((acc & ((1 << (sh + 10)) - 1))
                                                << 64) |
                                               from_bytes(buf[p:p + 8], 'big'))
                                        sh += 64
                                        p += 8
                                    e = table[(acc >> (sh - 3)) & 8191]
                                    if not e:
                                        rollback = used
                                        break
                                    sh -= e & 15
                                    used += e & 15
                                    e >>= 4
                                    total += e
                                    if e < 64:
                                        break
                                if rollback:
                                    break
                                runs[which] = total
                            if rollback:
                                break
                            n1, n2 = runs
                        x = a0 if a0 > 0 else 0
                        end = x + n1
                        if end > width:
                            end = width
                        if end > x and color != last:
                            cur.append(x)
                            last = color
                        x1 = end + n2
                        if x1 > width:
                            x1 = width
                        if x1 > end and (color ^ 1) != last:
                            cur.append(end)
                            last = color ^ 1
                        a0 = x1
                        if x1 < width:
                            while ref[i] <= x1:
                                i += 2
                    if a0 < width:
                        continue
                    # the row is complete
                    if y >= max_rows or max_pixels < width * (y + 1):
                        raise self.InvalidData("CCITT image is too large")
                    output_line(y, cur)
                    y += 1
                    if rows and rows <= y:
                        self._y = y
                        return
                    cur.insert(0, -1)
                    cur.extend(sentinels)
                    ref = cur
                    cur = []
                    last = 1
                    a0 = -1
                    color = 1
                    i = 1
                    if bytealign:
                        sh -= (sh + 10) & 7
                pos = ((p << 3) - sh - 10) - rollback
            # The rest of this row, or the rest of the data, bit by bit.
            if self._nbits <= pos:
                self._y = y
                return
            self._ref = ref
            self._y = y
            pos = self._slow(pos, a0, color, cur, last)
            if pos < 0:
                return
            ref = self._ref
            y = self._y

    def _slow(self, pos, a0, color, cur, last):
        """Decode from bit ``pos`` one coding operation at a time, reading
        every code word bit by bit, until a row is complete or the decoding is
        over. ``a0``, ``color`` and ``cur`` (the changing elements so far, the
        last painted colour being ``last``) describe the row in progress.
        Returns the position at which the next row starts, -1 at the end."""
        width = self.width
        data = self._buf
        nbits = self._nbits
        reader = _tables().reader
        modes = reader['mode']
        line = bytearray(self._ones)
        for index in range(0, len(cur), 2):
            start = cur[index]
            end = cur[index + 1] if index + 1 < len(cur) else max(a0, 0)
            line[start:end] = bytes(end - start)
        curpos = a0
        while True:
            value, pos = _read_code(modes, data, pos, nbits)
            if value is _END:
                return -1
            if value is _BAD:
                raise self.InvalidData(None)
            if isinstance(value, int):
                x1 = _find_b(self._ref, curpos, color)[0] + value
                x0 = max(0, curpos)
                x1 = max(0, min(width, x1))
                low, high = (x1, x0) if x1 < x0 else (x0, x1)
                if low < high:
                    line[low:high] = bytes([color]) * (high - low)
                curpos = x1
                color = 1 - color
            elif value == 'p':
                x1 = _find_b(self._ref, curpos, color)[1]
                start = max(0, curpos)
                if start < x1:
                    line[start:x1] = bytes([color]) * (x1 - start)
                curpos = x1
            elif value == 'h':
                runs = []
                for run_color in (color, 1 - color):
                    total = 0
                    while True:
                        run, pos = _read_code(
                            reader['white' if run_color else 'black'],
                            data, pos, nbits)
                        if run is _END:
                            return -1
                        if run is _BAD:
                            raise self.InvalidData()
                        total += run
                        if run < 64:
                            break
                    runs.append(total)
                start = max(0, curpos)
                end1 = min(width, start + runs[0])
                end2 = min(width, end1 + runs[1])
                if start < end1:
                    line[start:end1] = bytes([color]) * (end1 - start)
                if end1 < end2:
                    line[end1:end2] = bytes([1 - color]) * (end2 - end1)
                curpos = end2
            elif value == 'u':
                result = self._slow_uncompressed(pos, line, curpos, color)
                if result is None:
                    return -1
                pos, line, curpos, color = result
            elif value == 'e':
                return -1
            else:
                raise self.InvalidData(value)
            if width <= curpos:
                if self._row_done(line):
                    return -1
                line = bytearray(self._ones)
                curpos = -1
                color = 1
                if self.bytealign:
                    pos = (pos + 7) & ~7
            if curpos < 0:
                return pos

    def _row_done(self, line):
        """Output a row of pixels; True when the Rows limit ends the decoding."""
        self._check_size()
        changes = _changes_of(line)
        self.output_line(self._y, changes)
        self._y += 1
        self._ref = [-1] + changes + [self.width] * 3
        return bool(self.rows and self.rows <= self._y)

    def _slow_uncompressed(self, pos, line, curpos, color):
        """Uncompressed mode: pixels spelt out until the exit code. Returns
        ``(pos, line, curpos, color)``, or None when the decoding is over."""
        width = self.width
        data = self._buf
        codes = _tables().reader['uncompressed']
        skip = False
        while not skip:
            value, pos = _read_code(codes, data, pos, self._nbits)
            if value is _END:
                return None
            if value is _BAD:
                raise self.InvalidData()
            tag, pixels = value
            for pixel in pixels:
                if curpos < 0:
                    curpos = 0
                line[curpos] = 1 - int(pixel)
                curpos += 1
                if width <= curpos:
                    if self._row_done(line):
                        return None
                    line = bytearray(self._ones)
                    curpos = -1
                    color = 1
                    if self.bytealign:
                        pos = (pos + 7) & ~7
                        skip = True
                        break
            if tag is not None:
                # exit: the colour of the run that follows, unless the pixels
                # of the code ended the row
                if not skip and 0 <= curpos:
                    color = 1 - tag
                break
        return pos, line, curpos, color


##  CCITTG3Parser
##
class CCITTG3Parser(_RowOutput):
    """Group 3 (T.4) decoder, 1-D or mixed 1-D and 2-D rows."""

    InvalidData = CCITTG4Parser.InvalidData
    EOL = '000000000001'

    def __init__(self, width, bytealign=False, end_of_line=False,
                 end_of_block=True, rows=0, damaged_rows_before_error=0, k=0,
                 reversed=False):
        if not 0 < width <= MAX_COLUMNS:
            raise self.InvalidData(
                "Unsupported CCITT image width {}".format(width))
        self.width = width
        # K > 0: mixed one- and two-dimensional coding (T.4, 4.2); every row
        # is preceded by a tag bit, 1 for a 1-D row and 0 for a 2-D row.
        self.k = k
        self.bytealign = bytealign
        self.end_of_line = end_of_line
        self.end_of_block = end_of_block
        self.rows = rows if rows and 0 < rows else 0
        self.damaged_rows_before_error = damaged_rows_before_error
        self.reversed = reversed
        self._rows = bytearray()
        self._data = b''
        self._buf = b''
        self._nbytes = 0
        self._nbits = 0
        self._bitpos = 0
        self._y = 0
        self._damaged_rows = 0
        self._last_line = None
        self._last_line_damaged = False
        self._reference_of = None
        self._reference_list = None
        self._align_after_eol = None

    def feedbytes(self, data):
        self._data = data = bytes(data)
        self._buf = data
        self._nbytes = len(data)
        self._nbits = nbits = len(data) * 8
        self._bitpos = 0
        while self._bitpos < nbits:
            if not self.end_of_block and self.rows and self.rows <= self._y:
                break
            try:
                line, finished = self._decode_next_line(self.bytealign)
            except self.InvalidData:
                self._bitpos = self._line_start
                if not self._recover_damaged_line():
                    raise
                continue
            if finished:
                return
            if line is None:
                break
            self._output_line(line, damaged=False)

    def _decode_next_line(self, bytealign):
        if bytealign and self._align_after_eol:
            eol_count = self._consume_eols()
            self._align_byte()
        else:
            if bytealign:
                self._align_byte()
            eol_count = self._consume_eols()
            if bytealign and eol_count and self._align_after_eol is None:
                self._align_after_eol = self._bitpos % 8 == 0
        if bytealign and self._align_after_eol and not eol_count:
            self._align_byte()
        if self.end_of_block and 6 <= eol_count:
            return None, True
        if self._nbits <= self._bitpos:
            return None, False
        if self._y and self._remaining_bits_are_padding():
            return None, False
        self._line_start = self._bitpos
        if self.end_of_line and not eol_count:
            raise self.InvalidData("Missing end-of-line code")
        if 0 < self.k and not self._read_bit():
            return self._decode_line_2d(), False
        return self._decode_line(), False

    def _read_bit(self):
        """The tag bit; the caller has checked that there is a bit left."""
        byte = self._data[self._bitpos >> 3]
        bit = bool(byte & (128 >> (self._bitpos & 7)))
        self._bitpos += 1
        return bit

    def _align_byte(self):
        remainder = self._bitpos % 8
        if remainder:
            self._bitpos += 8 - remainder

    def _remaining_bits_are_padding(self):
        if 7 < self._nbits - self._bitpos:
            return False
        return _next_set_bit(self._data, self._bitpos) < 0

    def _consume_eol(self):
        """Skip an EOL: eleven or more 0 bits and a 1."""
        start = self._bitpos
        first = _next_set_bit(self._data, start)
        if first < 0 or first - start < 11:
            return False
        self._bitpos = first + 1
        return True

    def _consume_eols(self):
        count = 0
        while self._consume_eol():
            count += 1
            if 0 < self.k:
                # A return-to-control sequence is EOL + tag bit, repeated.
                # The tag bit of the row itself is read by the caller.
                start = self._bitpos
                self._bitpos += 1
                following = self._consume_eol()
                self._bitpos = start
                if not following:
                    break
                self._bitpos += 1
        return count

    def _seek_eol(self):
        """Move to the next EOL (its last twelve bits) from the current bit."""
        pos = self._bitpos
        while True:
            first = _next_set_bit(self._data, pos)
            if first < 0:
                self._bitpos = self._nbits
                return False
            if 11 <= first - pos:
                self._bitpos = first - 11
                return True
            pos = first + 1

    def _recover_damaged_line(self):
        if (not self.end_of_line or
                self.damaged_rows_before_error <= self._damaged_rows or
                not self._seek_eol()):
            return False
        self._damaged_rows += 1
        self._prepare()
        if self._last_line is not None and not self._last_line_damaged:
            line = self._last_line
        else:
            line = []
        self._output_line(line, damaged=True)
        return True

    def _output_line(self, line, damaged):
        self._check_size()
        self.output_line(self._y, line)
        self._y += 1
        self._last_line = line
        self._last_line_damaged = damaged
        if not damaged:
            self._damaged_rows = 0

    def _slow_code(self, name):
        """The next code word of a table, read bit by bit."""
        value, self._bitpos = _read_code(
            _tables().reader[name], self._buf, self._bitpos, self._nbits)
        if value is _END:
            raise self.InvalidData("Truncated CCITT Group 3 data")
        if value is _BAD:
            raise self.InvalidData(
                "Invalid CCITT Group 3 code at bit {}".format(self._bitpos))
        return value

    def _decode_line(self):
        """Decode a one-dimensional row (T.4, 4.1): runs of alternating colour."""
        self._prepare()
        changes = self._fast_line()
        if changes is None:
            changes = self._slow_line()
        return changes

    def _fast_line(self):
        """The row if it can be read with the tables, None to read it again
        with the exact reader: near the end of the data, or on any problem."""
        width = self.width
        nbytes = self._nbytes
        buf = self._buf
        tables = _tables()
        white = tables.white
        black = tables.black
        bitpos = self._bitpos
        p = bitpos >> 3
        if p + 8 > nbytes:
            return None
        acc = int.from_bytes(buf[p:p + 8], 'big')
        cnt = 64 - (bitpos & 7)
        p += 8
        changes = []
        last = 1
        color = 1
        position = 0
        while True:
            table = white if color else black
            total = 0
            while True:
                if cnt < 16:
                    if p + 8 > nbytes:
                        return None
                    acc = (((acc & ((1 << cnt) - 1)) << 64) |
                           int.from_bytes(buf[p:p + 8], 'big'))
                    cnt += 64
                    p += 8
                e = table[(acc >> (cnt - 13)) & 8191]
                if not e:
                    return None
                cnt -= e & 15
                e >>= 4
                total += e
                if width < position + total:
                    return None
                if e < 64:
                    break
            if total:
                if color != last:
                    changes.append(position)
                    last = color
                position += total
            if position == width:
                break
            color ^= 1
        self._bitpos = (p << 3) - cnt
        return changes

    def _slow_line(self):
        width = self.width
        changes = []
        last = 1
        position = 0
        color = 1
        while True:
            run = self._slow_code('white' if color else 'black')
            end = position + run
            if width < end:
                raise self.InvalidData(
                    "CCITT Group 3 row exceeds {} columns".format(width))
            last = _paint(changes, last, position, end, color)
            position = end
            if run < 64:
                if position == width:
                    break
                color = 1 - color
        return changes

    def _reference(self):
        """-1, the changing elements of the previous row, three at the width.
        Kept until the previous row changes, so that rows that fail to decode
        do not copy it again and again."""
        if (self._reference_list is None or
                self._reference_of is not self._last_line):
            width = self.width
            line = self._last_line if self._last_line is not None else []
            self._reference_list = [-1] + line + [width] * 3
            self._reference_of = self._last_line
        return self._reference_list

    def _decode_line_2d(self):
        """Decode a row coded relative to the previous row (T.4, 4.2.1)."""
        self._prepare()
        changes = self._fast_line_2d()
        if changes is None:
            changes = self._slow_line_2d()
        return changes

    def _fast_line_2d(self):
        """Like _fast_line for a row coded with the modes (the loop is that of
        the Group 4 decoder); None to read the row again with the exact
        reader."""
        width = self.width
        nbytes = self._nbytes
        buf = self._buf
        tables = _tables()
        mode = tables.mode
        white = tables.white
        black = tables.black
        from_bytes = int.from_bytes
        bitpos = self._bitpos
        p = bitpos >> 3
        if p + 8 > nbytes:
            return None
        ref = self._reference()
        acc = from_bytes(buf[p:p + 8], 'big')
        sh = 54 - (bitpos & 7)
        p += 8
        changes = []
        last = 1
        a0 = -1
        color = 1
        i = 1
        while a0 < width:
            if sh < 22:
                if p + 8 > nbytes:
                    return None
                acc = (((acc & ((1 << (sh + 10)) - 1)) << 64) |
                       from_bytes(buf[p:p + 8], 'big'))
                sh += 64
                p += 8
            e = mode[(acc >> sh) & 1023]
            if e == 49:
                x1 = ref[i]
                if color != last:
                    changes.append(a0)
                    last = color
                sh -= 1
                a0 = x1
                color ^= 1
                i += 1
            elif not e:
                return None
            elif e < 112:
                x1 = ref[i] + (e >> 4) - 3
                if x1 < 0 or x1 < a0 or x1 > width:
                    return None
                if x1 > a0 and color != last:
                    changes.append(a0)
                    last = color
                sh -= e & 15
                a0 = x1
                color ^= 1
                if x1 < width:
                    if x1 < ref[i]:
                        if ref[i - 1] > x1:
                            i -= 1
                        else:
                            i += 1
                    else:
                        i += 1
                        while ref[i] <= x1:
                            i += 2
            elif e < 128:
                x1 = ref[i + 1]
                if color != last:
                    changes.append(a0)
                    last = color
                sh -= 4
                a0 = x1
                i += 2
            else:
                runs = [0, 0]
                sh -= 3
                for which in (0, 1):
                    table = white if (color ^ which) else black
                    total = 0
                    while True:
                        if sh < 6:
                            if p + 8 > nbytes:
                                return None
                            acc = (((acc & ((1 << (sh + 10)) - 1)) << 64) |
                                   from_bytes(buf[p:p + 8], 'big'))
                            sh += 64
                            p += 8
                        e = table[(acc >> (sh - 3)) & 8191]
                        if not e:
                            return None
                        sh -= e & 15
                        e >>= 4
                        total += e
                        if e < 64:
                            break
                    runs[which] = total
                x = a0 if a0 > 0 else 0
                middle = x + runs[0]
                x1 = middle + runs[1]
                if x1 > width:
                    return None
                if middle > x and color != last:
                    changes.append(x)
                    last = color
                if x1 > middle and (color ^ 1) != last:
                    changes.append(middle)
                    last = color ^ 1
                a0 = x1
                if x1 < width:
                    while ref[i] <= x1:
                        i += 2
        self._bitpos = (p << 3) - sh - 10
        return changes

    def _slow_line_2d(self):
        width = self.width
        reference = self._reference()
        changes = []
        last = 1
        a0 = -1
        color = 1
        while a0 < width:
            mode = self._slow_code('mode')
            start = max(a0, 0)
            b1, b2 = _find_b(reference, a0, color)
            if mode == 'p':
                end = b2
            elif mode == 'h':
                runs = []
                for run_color in (color, 1 - color):
                    total = 0
                    while True:
                        run = self._slow_code('white' if run_color else 'black')
                        total += run
                        if run < 64:
                            break
                    runs.append(total)
                end = start + runs[0] + runs[1]
                if width < end:
                    raise self.InvalidData(
                        "CCITT Group 3 row exceeds {} columns".format(width))
                last = _paint(changes, last, start, start + runs[0], color)
                last = _paint(changes, last, start + runs[0], end, 1 - color)
                a0 = end
                continue
            elif isinstance(mode, int):
                end = b1 + mode
                if end < start or width < end:
                    raise self.InvalidData(
                        "Invalid CCITT Group 3 vertical mode at bit {}"
                        .format(self._bitpos))
            else:
                raise self.InvalidData(
                    "Unsupported CCITT 2-D mode {!r}".format(mode))
            last = _paint(changes, last, start, end, color)
            a0 = end
            if mode != 'p':
                color = 1 - color
        return changes


##  CCITTFaxDecoder
##
class CCITTFaxDecoder(CCITTG4Parser):

    def __init__(self, width, bytealign=False, reversed=False, rows=0):
        CCITTG4Parser.__init__(self, width, bytealign=bytealign, rows=rows,
                               reversed=reversed)


class CCITTG3FaxDecoder(CCITTG3Parser):

    def __init__(self, width, bytealign=False, reversed=False,
                 end_of_line=False, end_of_block=True, rows=0,
                 damaged_rows_before_error=0, k=0):
        CCITTG3Parser.__init__(
            self,
            width,
            bytealign=bytealign,
            end_of_line=end_of_line,
            end_of_block=end_of_block,
            rows=rows,
            damaged_rows_before_error=damaged_rows_before_error,
            k=k,
            reversed=reversed,
        )


def ccittfaxdecode(data, params):
    K = params.get('K', 0)
    cols = params.get('Columns', 1728)
    bytealign = params.get('EncodedByteAlign')
    reversed = params.get('BlackIs1')
    if K < 0:
        parser = CCITTFaxDecoder(
            cols, bytealign=bytealign, reversed=reversed,
            rows=params.get('Rows', 0))
    else:
        parser = CCITTG3FaxDecoder(
            cols,
            bytealign=bytealign,
            reversed=reversed,
            end_of_line=params.get('EndOfLine', False),
            end_of_block=params.get('EndOfBlock', True),
            rows=params.get('Rows', 0),
            damaged_rows_before_error=params.get(
                'DamagedRowsBeforeError', 0),
            k=K,
        )
    parser.feedbytes(data)
    return parser.close()


decode = ccittfaxdecode
