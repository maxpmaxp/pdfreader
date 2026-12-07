# FROZEN COPY of pdfreader/filters/ccittfax.py as of the commit before the
# table-driven rewrite (issue #270). It is the oracle of the differential tests
# in test_ccitt_differential.py and must never be edited or optimised: the new
# decoder has to produce the same rows and raise the same exceptions.
# This test-only module is not part of the wheel.
#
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


import array
import bisect
import logging
log = logging.getLogger(__name__)

filter_names = ('CCITTFaxDecode', 'CCF')

# Resource limits. Columns and Rows come from the (untrusted) stream
# dictionary and one coded row can be as small as a single bit, so the output
# size is bounded explicitly: at most MAX_COLUMNS columns, MAX_ROWS rows and
# MAX_PIXELS pixels (128 MiB packed). A 600 dpi A0 sheet is about 19866 x
# 28087 (558 million pixels) so it fits; the limits are several times larger
# than any real fax or scan page in columns and rows.
MAX_COLUMNS = 1 << 17
MAX_ROWS = 1 << 20
MAX_PIXELS = 1 << 30

_WHITE_IS_1 = bytes(bytearray([48, 49]) + bytearray(254))
_BLACK_IS_1 = bytes(bytearray([49, 48]) + bytearray(254))


def _blank_line(width):
    return array.array('b', b'\x01') * width


def _row_changes(line):
    """Positions where a row (1 white, 0 black) changes colour, starting white.

    Costs one C-level scan per run instead of a Python step per pixel.
    """
    if hasattr(line, 'tobytes'):
        data = line.tobytes()
    else:
        data = bytes(bytearray(line))
    changes = []
    position = 0
    wanted = b'\x00'
    while True:
        position = data.find(wanted, position)
        if position < 0:
            return changes
        changes.append(position)
        wanted = b'\x01' if wanted == b'\x00' else b'\x00'


def _pack_row(bits, reverse):
    """Pack a row of 0/1 values MSB first, zero padding the last byte."""
    count = len(bits)
    if not count:
        return b''
    text = bits.tobytes().translate(_BLACK_IS_1 if reverse else _WHITE_IS_1)
    text += b'0' * (-count % 8)
    return int(text, 2).to_bytes(len(text) // 8, 'big')


##  BitParser
##
class BitParser:

    def __init__(self):
        self._pos = 0

    @classmethod
    def add(klass, root, v, bits):
        p = root
        b = None
        for i in range(len(bits)):
            if 0 < i:
                if p[b] is None:
                    p[b] = [None, None]
                p = p[b]
            if bits[i] == '1':
                b = 1
            else:
                b = 0
        p[b] = v

    def feedbytes(self, data):
        for b in data:
            for m in (128, 64, 32, 16, 8, 4, 2, 1):
                self._parse_bit(b & m)

    def _parse_bit(self, x):
        if x:
            v = self._state[1]
        else:
            v = self._state[0]
        self._pos += 1
        if isinstance(v, list):
            self._state = v
        else:
            self._state = self._accept(v)


##  CCITTG4Parser
##
class CCITTG4Parser(BitParser):

    MODE = [None, None]
    BitParser.add(MODE, 0,   '1')
    BitParser.add(MODE, +1,  '011')
    BitParser.add(MODE, -1,  '010')
    BitParser.add(MODE, 'h', '001')
    BitParser.add(MODE, 'p', '0001')
    BitParser.add(MODE, +2,  '000011')
    BitParser.add(MODE, -2,  '000010')
    BitParser.add(MODE, +3,  '0000011')
    BitParser.add(MODE, -3,  '0000010')
    BitParser.add(MODE, 'u', '0000001111')
    BitParser.add(MODE, 'x1', '0000001000')
    BitParser.add(MODE, 'x2', '0000001001')
    BitParser.add(MODE, 'x3', '0000001010')
    BitParser.add(MODE, 'x4', '0000001011')
    BitParser.add(MODE, 'x5', '0000001100')
    BitParser.add(MODE, 'x6', '0000001101')
    BitParser.add(MODE, 'x7', '0000001110')
    BitParser.add(MODE, 'e', '000000000001000000000001')

    WHITE = [None, None]
    BitParser.add(WHITE, 0   , '00110101')
    BitParser.add(WHITE, 1   , '000111')
    BitParser.add(WHITE, 2   , '0111')
    BitParser.add(WHITE, 3   , '1000')
    BitParser.add(WHITE, 4   , '1011')
    BitParser.add(WHITE, 5   , '1100')
    BitParser.add(WHITE, 6   , '1110')
    BitParser.add(WHITE, 7   , '1111')
    BitParser.add(WHITE, 8   , '10011')
    BitParser.add(WHITE, 9   , '10100')
    BitParser.add(WHITE, 10  , '00111')
    BitParser.add(WHITE, 11  , '01000')
    BitParser.add(WHITE, 12  , '001000')
    BitParser.add(WHITE, 13  , '000011')
    BitParser.add(WHITE, 14  , '110100')
    BitParser.add(WHITE, 15  , '110101')
    BitParser.add(WHITE, 16  , '101010')
    BitParser.add(WHITE, 17  , '101011')
    BitParser.add(WHITE, 18  , '0100111')
    BitParser.add(WHITE, 19  , '0001100')
    BitParser.add(WHITE, 20  , '0001000')
    BitParser.add(WHITE, 21  , '0010111')
    BitParser.add(WHITE, 22  , '0000011')
    BitParser.add(WHITE, 23  , '0000100')
    BitParser.add(WHITE, 24  , '0101000')
    BitParser.add(WHITE, 25  , '0101011')
    BitParser.add(WHITE, 26  , '0010011')
    BitParser.add(WHITE, 27  , '0100100')
    BitParser.add(WHITE, 28  , '0011000')
    BitParser.add(WHITE, 29  , '00000010')
    BitParser.add(WHITE, 30  , '00000011')
    BitParser.add(WHITE, 31  , '00011010')
    BitParser.add(WHITE, 32  , '00011011')
    BitParser.add(WHITE, 33  , '00010010')
    BitParser.add(WHITE, 34  , '00010011')
    BitParser.add(WHITE, 35  , '00010100')
    BitParser.add(WHITE, 36  , '00010101')
    BitParser.add(WHITE, 37  , '00010110')
    BitParser.add(WHITE, 38  , '00010111')
    BitParser.add(WHITE, 39  , '00101000')
    BitParser.add(WHITE, 40  , '00101001')
    BitParser.add(WHITE, 41  , '00101010')
    BitParser.add(WHITE, 42  , '00101011')
    BitParser.add(WHITE, 43  , '00101100')
    BitParser.add(WHITE, 44  , '00101101')
    BitParser.add(WHITE, 45  , '00000100')
    BitParser.add(WHITE, 46  , '00000101')
    BitParser.add(WHITE, 47  , '00001010')
    BitParser.add(WHITE, 48  , '00001011')
    BitParser.add(WHITE, 49  , '01010010')
    BitParser.add(WHITE, 50  , '01010011')
    BitParser.add(WHITE, 51  , '01010100')
    BitParser.add(WHITE, 52  , '01010101')
    BitParser.add(WHITE, 53  , '00100100')
    BitParser.add(WHITE, 54  , '00100101')
    BitParser.add(WHITE, 55  , '01011000')
    BitParser.add(WHITE, 56  , '01011001')
    BitParser.add(WHITE, 57  , '01011010')
    BitParser.add(WHITE, 58  , '01011011')
    BitParser.add(WHITE, 59  , '01001010')
    BitParser.add(WHITE, 60  , '01001011')
    BitParser.add(WHITE, 61  , '00110010')
    BitParser.add(WHITE, 62  , '00110011')
    BitParser.add(WHITE, 63  , '00110100')
    BitParser.add(WHITE, 64  , '11011')
    BitParser.add(WHITE, 128 , '10010')
    BitParser.add(WHITE, 192 , '010111')
    BitParser.add(WHITE, 256 , '0110111')
    BitParser.add(WHITE, 320 , '00110110')
    BitParser.add(WHITE, 384 , '00110111')
    BitParser.add(WHITE, 448 , '01100100')
    BitParser.add(WHITE, 512 , '01100101')
    BitParser.add(WHITE, 576 , '01101000')
    BitParser.add(WHITE, 640 , '01100111')
    BitParser.add(WHITE, 704 , '011001100')
    BitParser.add(WHITE, 768 , '011001101')
    BitParser.add(WHITE, 832 , '011010010')
    BitParser.add(WHITE, 896 , '011010011')
    BitParser.add(WHITE, 960 , '011010100')
    BitParser.add(WHITE, 1024, '011010101')
    BitParser.add(WHITE, 1088, '011010110')
    BitParser.add(WHITE, 1152, '011010111')
    BitParser.add(WHITE, 1216, '011011000')
    BitParser.add(WHITE, 1280, '011011001')
    BitParser.add(WHITE, 1344, '011011010')
    BitParser.add(WHITE, 1408, '011011011')
    BitParser.add(WHITE, 1472, '010011000')
    BitParser.add(WHITE, 1536, '010011001')
    BitParser.add(WHITE, 1600, '010011010')
    BitParser.add(WHITE, 1664, '011000')
    BitParser.add(WHITE, 1728, '010011011')
    BitParser.add(WHITE, 1792, '00000001000')
    BitParser.add(WHITE, 1856, '00000001100')
    BitParser.add(WHITE, 1920, '00000001101')
    BitParser.add(WHITE, 1984, '000000010010')
    BitParser.add(WHITE, 2048, '000000010011')
    BitParser.add(WHITE, 2112, '000000010100')
    BitParser.add(WHITE, 2176, '000000010101')
    BitParser.add(WHITE, 2240, '000000010110')
    BitParser.add(WHITE, 2304, '000000010111')
    BitParser.add(WHITE, 2368, '000000011100')
    BitParser.add(WHITE, 2432, '000000011101')
    BitParser.add(WHITE, 2496, '000000011110')
    BitParser.add(WHITE, 2560, '000000011111')

    BLACK = [None, None]
    BitParser.add(BLACK, 0   , '0000110111')
    BitParser.add(BLACK, 1   , '010')
    BitParser.add(BLACK, 2   , '11')
    BitParser.add(BLACK, 3   , '10')
    BitParser.add(BLACK, 4   , '011')
    BitParser.add(BLACK, 5   , '0011')
    BitParser.add(BLACK, 6   , '0010')
    BitParser.add(BLACK, 7   , '00011')
    BitParser.add(BLACK, 8   , '000101')
    BitParser.add(BLACK, 9   , '000100')
    BitParser.add(BLACK, 10  , '0000100')
    BitParser.add(BLACK, 11  , '0000101')
    BitParser.add(BLACK, 12  , '0000111')
    BitParser.add(BLACK, 13  , '00000100')
    BitParser.add(BLACK, 14  , '00000111')
    BitParser.add(BLACK, 15  , '000011000')
    BitParser.add(BLACK, 16  , '0000010111')
    BitParser.add(BLACK, 17  , '0000011000')
    BitParser.add(BLACK, 18  , '0000001000')
    BitParser.add(BLACK, 19  , '00001100111')
    BitParser.add(BLACK, 20  , '00001101000')
    BitParser.add(BLACK, 21  , '00001101100')
    BitParser.add(BLACK, 22  , '00000110111')
    BitParser.add(BLACK, 23  , '00000101000')
    BitParser.add(BLACK, 24  , '00000010111')
    BitParser.add(BLACK, 25  , '00000011000')
    BitParser.add(BLACK, 26  , '000011001010')
    BitParser.add(BLACK, 27  , '000011001011')
    BitParser.add(BLACK, 28  , '000011001100')
    BitParser.add(BLACK, 29  , '000011001101')
    BitParser.add(BLACK, 30  , '000001101000')
    BitParser.add(BLACK, 31  , '000001101001')
    BitParser.add(BLACK, 32  , '000001101010')
    BitParser.add(BLACK, 33  , '000001101011')
    BitParser.add(BLACK, 34  , '000011010010')
    BitParser.add(BLACK, 35  , '000011010011')
    BitParser.add(BLACK, 36  , '000011010100')
    BitParser.add(BLACK, 37  , '000011010101')
    BitParser.add(BLACK, 38  , '000011010110')
    BitParser.add(BLACK, 39  , '000011010111')
    BitParser.add(BLACK, 40  , '000001101100')
    BitParser.add(BLACK, 41  , '000001101101')
    BitParser.add(BLACK, 42  , '000011011010')
    BitParser.add(BLACK, 43  , '000011011011')
    BitParser.add(BLACK, 44  , '000001010100')
    BitParser.add(BLACK, 45  , '000001010101')
    BitParser.add(BLACK, 46  , '000001010110')
    BitParser.add(BLACK, 47  , '000001010111')
    BitParser.add(BLACK, 48  , '000001100100')
    BitParser.add(BLACK, 49  , '000001100101')
    BitParser.add(BLACK, 50  , '000001010010')
    BitParser.add(BLACK, 51  , '000001010011')
    BitParser.add(BLACK, 52  , '000000100100')
    BitParser.add(BLACK, 53  , '000000110111')
    BitParser.add(BLACK, 54  , '000000111000')
    BitParser.add(BLACK, 55  , '000000100111')
    BitParser.add(BLACK, 56  , '000000101000')
    BitParser.add(BLACK, 57  , '000001011000')
    BitParser.add(BLACK, 58  , '000001011001')
    BitParser.add(BLACK, 59  , '000000101011')
    BitParser.add(BLACK, 60  , '000000101100')
    BitParser.add(BLACK, 61  , '000001011010')
    BitParser.add(BLACK, 62  , '000001100110')
    BitParser.add(BLACK, 63  , '000001100111')
    BitParser.add(BLACK, 64  , '0000001111')
    BitParser.add(BLACK, 128 , '000011001000')
    BitParser.add(BLACK, 192 , '000011001001')
    BitParser.add(BLACK, 256 , '000001011011')
    BitParser.add(BLACK, 320 , '000000110011')
    BitParser.add(BLACK, 384 , '000000110100')
    BitParser.add(BLACK, 448 , '000000110101')
    BitParser.add(BLACK, 512 , '0000001101100')
    BitParser.add(BLACK, 576 , '0000001101101')
    BitParser.add(BLACK, 640 , '0000001001010')
    BitParser.add(BLACK, 704 , '0000001001011')
    BitParser.add(BLACK, 768 , '0000001001100')
    BitParser.add(BLACK, 832 , '0000001001101')
    BitParser.add(BLACK, 896 , '0000001110010')
    BitParser.add(BLACK, 960 , '0000001110011')
    BitParser.add(BLACK, 1024, '0000001110100')
    BitParser.add(BLACK, 1088, '0000001110101')
    BitParser.add(BLACK, 1152, '0000001110110')
    BitParser.add(BLACK, 1216, '0000001110111')
    BitParser.add(BLACK, 1280, '0000001010010')
    BitParser.add(BLACK, 1344, '0000001010011')
    BitParser.add(BLACK, 1408, '0000001010100')
    BitParser.add(BLACK, 1472, '0000001010101')
    BitParser.add(BLACK, 1536, '0000001011010')
    BitParser.add(BLACK, 1600, '0000001011011')
    BitParser.add(BLACK, 1664, '0000001100100')
    BitParser.add(BLACK, 1728, '0000001100101')
    BitParser.add(BLACK, 1792, '00000001000')
    BitParser.add(BLACK, 1856, '00000001100')
    BitParser.add(BLACK, 1920, '00000001101')
    BitParser.add(BLACK, 1984, '000000010010')
    BitParser.add(BLACK, 2048, '000000010011')
    BitParser.add(BLACK, 2112, '000000010100')
    BitParser.add(BLACK, 2176, '000000010101')
    BitParser.add(BLACK, 2240, '000000010110')
    BitParser.add(BLACK, 2304, '000000010111')
    BitParser.add(BLACK, 2368, '000000011100')
    BitParser.add(BLACK, 2432, '000000011101')
    BitParser.add(BLACK, 2496, '000000011110')
    BitParser.add(BLACK, 2560, '000000011111')

    # Uncompressed mode (ITU-T T.6, Table 4). It is entered with the extension
    # code 0000001111 (the 'u' mode above). In it the coding line is spelt out
    # pixel by pixel, a 1 being a black and a 0 a white pixel (the polarity of
    # the tag bit T below: T = 1 black, T = 0 white). Image patterns, a run of
    # zero to four white pixels followed by one black pixel, are sent as they
    # are; five white pixels in a row (00000) are sent as 000001.
    UNCOMPRESSED = [None, None]
    BitParser.add(UNCOMPRESSED, '1', '1')
    BitParser.add(UNCOMPRESSED, '01', '01')
    BitParser.add(UNCOMPRESSED, '001', '001')
    BitParser.add(UNCOMPRESSED, '0001', '0001')
    BitParser.add(UNCOMPRESSED, '00001', '00001')
    BitParser.add(UNCOMPRESSED, '00000', '000001')
    # Exit from uncompressed mode: 0000001T carries no pixels and every extra
    # leading zero adds one white pixel, up to four (00000000001T). T is the
    # colour of the run that continues the coding line in the 2-D mode. The
    # entries are named 'T', the tag bit and the white pixels of the code word.
    for _extra in range(5):
        for _tag in '01':
            BitParser.add(UNCOMPRESSED, 'T' + _tag + '0' * _extra,
                          '0' * (6 + _extra) + '1' + _tag)
    del _extra, _tag

    class EOFB(Exception):
        pass

    class InvalidData(Exception):
        pass

    class ByteSkip(Exception):
        pass

    def __init__(self, width, bytealign=False, rows=0):
        BitParser.__init__(self)
        if not 0 < width <= MAX_COLUMNS:
            raise self.InvalidData(
                "Unsupported CCITT image width {}".format(width))
        self.width = width
        self.bytealign = bytealign
        self.rows = rows if rows and 0 < rows else 0
        self.reset()

    def _check_size(self):
        if MAX_ROWS <= self._y or MAX_PIXELS < self.width * (self._y + 1):
            raise self.InvalidData("CCITT image is too large")

    def feedbytes(self, data):
        for b in data:
            try:
                for m in (128, 64, 32, 16, 8, 4, 2, 1):
                    self._parse_bit(b & m)
            except self.ByteSkip:
                self._accept = self._parse_mode
                self._state = self.MODE
            except self.EOFB:
                break

    def _parse_mode(self, mode):
        if mode == 'p':
            self._do_pass()
            self._flush_line()
            return self.MODE
        elif mode == 'h':
            self._n1 = 0
            self._accept = self._parse_horiz1
            if self._color:
                return self.WHITE
            else:
                return self.BLACK
        elif mode == 'u':
            self._accept = self._parse_uncompressed
            return self.UNCOMPRESSED
        elif mode == 'e':
            raise self.EOFB
        elif isinstance(mode, int):
            self._do_vertical(mode)
            self._flush_line()
            return self.MODE
        else:
            raise self.InvalidData(mode)

    def _parse_horiz1(self, n):
        if n is None:
            raise self.InvalidData
        self._n1 += n
        if n < 64:
            self._n2 = 0
            self._color = 1-self._color
            self._accept = self._parse_horiz2
        if self._color:
            return self.WHITE
        else:
            return self.BLACK

    def _parse_horiz2(self, n):
        if n is None:
            raise self.InvalidData
        self._n2 += n
        if n < 64:
            self._color = 1-self._color
            self._accept = self._parse_mode
            self._do_horizontal(self._n1, self._n2)
            self._flush_line()
            return self.MODE
        elif self._color:
            return self.WHITE
        else:
            return self.BLACK

    def _parse_uncompressed(self, bits):
        if not bits:
            raise self.InvalidData
        if bits.startswith('T'):
            # exit code: the pixels it carries, then the colour of the next run
            # (tag 1 is black, which is 0 in the coding line)
            self._accept = self._parse_mode
            self._do_uncompressed(bits[2:])
            if 0 <= self._curpos:
                # at the start of a row the next run is white whatever the tag says
                self._color = 1 - int(bits[1])
            return self.MODE
        else:
            self._do_uncompressed(bits)
            return self.UNCOMPRESSED

    def _get_bits(self):
        return ''.join(str(b) for b in self._curline[:self._curpos])

    def _get_refline(self, i):
        if i < 0:
            return '[]'+''.join(str(b) for b in self._refline)
        elif len(self._refline) <= i:
            return ''.join(str(b) for b in self._refline)+'[]'
        else:
            return (''.join(str(b) for b in self._refline[:i]) +
                    '['+str(self._refline[i])+']' +
                    ''.join(str(b) for b in self._refline[i+1:]))

    def reset(self):
        self._y = 0
        self._curline = _blank_line(self.width)
        self._reset_line()
        self._accept = self._parse_mode
        self._state = self.MODE

    @staticmethod
    def output_line(y, bits):
        print (y, ''.join(str(b) for b in bits))

    def _reset_line(self):
        self._refline = self._curline
        self._refchanges = _row_changes(self._refline)
        self._curline = _blank_line(self.width)
        self._curpos = -1
        self._color = 1

    def _flush_line(self):
        if self.width <= self._curpos:
            self._check_size()
            self.output_line(self._y, self._curline)
            self._y += 1
            if self.rows and self.rows <= self._y:
                raise self.EOFB
            self._reset_line()
            if self.bytealign:
                raise self.ByteSkip

    def _find_b1_b2(self):
        """Reference-row changing elements b1 and b2 (T.6, 2.2)."""
        changes = self._refchanges
        index = bisect.bisect_right(changes, self._curpos)
        if index % 2 != (0 if self._color else 1):
            index += 1
        b1 = changes[index] if index < len(changes) else self.width
        b2 = changes[index + 1] if index + 1 < len(changes) else self.width
        return b1, b2

    def _fill(self, start, end, color):
        if start < end:
            self._curline[start:end] = array.array('b', [color]) * (end - start)

    def _do_vertical(self, dx):
        x1 = self._find_b1_b2()[0] + dx
        x0 = max(0, self._curpos)
        x1 = max(0, min(self.width, x1))
        if x1 < x0:
            self._fill(x1, x0, self._color)
        else:
            self._fill(x0, x1, self._color)
        self._curpos = x1
        self._color = 1-self._color

    def _do_pass(self):
        x1 = self._find_b1_b2()[1]
        self._fill(max(0, self._curpos), x1, self._color)
        self._curpos = x1

    def _do_horizontal(self, n1, n2):
        if self._curpos < 0:
            self._curpos = 0
        x = self._curpos
        end1 = min(self.width, x + n1)
        self._fill(x, end1, self._color)
        end2 = min(self.width, end1 + n2)
        self._fill(end1, end2, 1-self._color)
        self._curpos = end2

    def _do_uncompressed(self, bits):
        # the coding line holds 1 for white and 0 for black, the patterns the opposite
        for c in bits:
            if self._curpos < 0:
                self._curpos = 0
            self._curline[self._curpos] = 1 - int(c)
            self._curpos += 1
            self._flush_line()


##  CCITTG3Parser
##
class CCITTG3Parser:

    WHITE = CCITTG4Parser.WHITE
    BLACK = CCITTG4Parser.BLACK
    EOL = '000000000001'
    InvalidData = CCITTG4Parser.InvalidData
    _check_size = CCITTG4Parser._check_size

    def __init__(self, width, bytealign=False, end_of_line=False,
                 end_of_block=True, rows=0, damaged_rows_before_error=0, k=0):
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
        self._data = b''
        self._bitpos = 0
        self._y = 0
        self._damaged_rows = 0
        self._last_line = None
        self._last_line_damaged = False
        self._changes = []
        self._changes_of = None
        self._align_after_eol = None

    def feedbytes(self, data):
        self._data = data
        self._bitpos = 0
        while self._bitpos < len(self._data) * 8:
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
        if len(self._data) * 8 <= self._bitpos:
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
        if len(self._data) * 8 <= self._bitpos:
            raise self.InvalidData("Truncated CCITT Group 3 data")
        byte = self._data[self._bitpos // 8]
        bit = bool(byte & (128 >> (self._bitpos % 8)))
        self._bitpos += 1
        return bit

    def _align_byte(self):
        remainder = self._bitpos % 8
        if remainder:
            self._bitpos += 8 - remainder

    def _remaining_bits_are_padding(self):
        remaining = len(self._data) * 8 - self._bitpos
        if 7 < remaining:
            return False
        return not any(
            self._data[index // 8] & (128 >> (index % 8))
            for index in range(self._bitpos, len(self._data) * 8)
        )

    def _consume_eol(self):
        start = self._bitpos
        zeros = 0
        while self._bitpos < len(self._data) * 8:
            if self._read_bit():
                if 11 <= zeros:
                    return True
                self._bitpos = start
                return False
            zeros += 1
        self._bitpos = start
        return False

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
        zeros = 0
        while self._bitpos < len(self._data) * 8:
            if self._read_bit():
                if 11 <= zeros:
                    self._bitpos -= 12
                    return True
                zeros = 0
            else:
                zeros += 1
        return False

    def _recover_damaged_line(self):
        if (not self.end_of_line or
                self.damaged_rows_before_error <= self._damaged_rows or
                not self._seek_eol()):
            return False
        self._damaged_rows += 1
        if self._last_line is not None and not self._last_line_damaged:
            line = self._last_line
        else:
            line = _blank_line(self.width)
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

    def _decode_run(self, tree):
        node = tree
        while isinstance(node, list):
            node = node[self._read_bit()]
            if node is None:
                raise self.InvalidData(
                    "Invalid CCITT Group 3 code at bit {}".format(self._bitpos))
        return node

    def _decode_line(self):
        line = _blank_line(self.width)
        position = 0
        color = 1
        while True:
            run = self._decode_run(self.WHITE if color else self.BLACK)
            end = position + run
            if self.width < end:
                raise self.InvalidData(
                    "CCITT Group 3 row exceeds {} columns".format(self.width))
            if not color:
                for index in range(position, end):
                    line[index] = color
            position = end
            if run < 64:
                if position == self.width:
                    break
                color = 1 - color
        return line

    def _decode_line_2d(self):
        """Decode a row coded relative to the previous row (T.4, 4.2.1)."""
        width = self.width
        reference = self._last_line
        changes = []
        if reference is not None:
            if self._changes_of is not reference:
                self._changes = _row_changes(reference)
                self._changes_of = reference
            changes = self._changes
        line = _blank_line(width)
        a0 = -1
        color = 1
        while a0 < width:
            # b1: first changing element right of a0 whose colour is
            # opposite to the one being coded; b2: the next change.
            index = bisect.bisect_right(changes, a0)
            if index % 2 != (0 if color else 1):
                index += 1
            b1 = changes[index] if index < len(changes) else width
            b2 = changes[index + 1] if index + 1 < len(changes) else width
            mode = self._decode_run(CCITTG4Parser.MODE)
            start = max(a0, 0)
            if mode == 'p':
                end = b2
            elif mode == 'h':
                runs = []
                for run_color in (color, 1 - color):
                    total = 0
                    while True:
                        run = self._decode_run(
                            self.WHITE if run_color else self.BLACK)
                        total += run
                        if run < 64:
                            break
                    runs.append(total)
                end = start + runs[0] + runs[1]
                if width < end:
                    raise self.InvalidData(
                        "CCITT Group 3 row exceeds {} columns".format(width))
                if not color:
                    line[start:start + runs[0]] = array.array(
                        'b', [0] * runs[0])
                else:
                    line[start + runs[0]:end] = array.array(
                        'b', [0] * runs[1])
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
            if not color:
                line[start:end] = array.array('b', [0] * (end - start))
            a0 = end
            if mode != 'p':
                color = 1 - color
        return line

    @staticmethod
    def output_line(y, bits):
        print(y, ''.join(str(b) for b in bits))


##  CCITTFaxDecoder
##
class CCITTFaxDecoder(CCITTG4Parser):

    def __init__(self, width, bytealign=False, reversed=False, rows=0):
        CCITTG4Parser.__init__(self, width, bytealign=bytealign, rows=rows)
        self.reversed = reversed
        self._rows = bytearray()

    def close(self):
        return bytes(self._rows)

    def output_line(self, y, bits):
        self._rows.extend(_pack_row(bits, self.reversed))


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
        )
        self.reversed = reversed
        self._rows = bytearray()

    def close(self):
        return bytes(self._rows)

    def output_line(self, y, bits):
        self._rows.extend(_pack_row(bits, self.reversed))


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
