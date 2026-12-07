"""Reference CCITT Group 3 and Group 4 encoder for tests and benchmarks.

Written from ITU-T T.4 (Group 3) and T.6 (Group 4) and independent of the
decoder in ``pdfreader.filters.ccittfax``. It is simple and slow on purpose:
it exists to produce deterministic streams for the differential tests and the
decoder benchmark, and it adds no runtime dependency.

A row is a list of *changing elements*: the strictly increasing columns where
the colour changes, starting from an imaginary white pixel before column 0.
``[]`` is a white row, ``[3, 5]`` has black pixels in columns 3 and 4.
"""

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

# make-up codes for 1792 .. 2560, shared by both colours
_EXTENDED_MAKEUP = """
00000001000 00000001100 00000001101 000000010010 000000010011
000000010100 000000010101 000000010110 000000010111 000000011100
000000011101 000000011110 000000011111
""".split()


def _run_codes(terminating, makeup):
    codes = dict((run, bits) for run, bits in enumerate(terminating))
    for number, bits in enumerate(makeup):
        codes[64 * (number + 1)] = bits
    for number, bits in enumerate(_EXTENDED_MAKEUP):
        codes[1792 + 64 * number] = bits
    return codes


#: code word of every run length that has one (terminating and make-up codes)
WHITE_CODES = _run_codes(_WHITE_TERMINATING, _WHITE_MAKEUP)
BLACK_CODES = _run_codes(_BLACK_TERMINATING, _BLACK_MAKEUP)

EOL = '000000000001'
PASS = '0001'
HORIZONTAL = '001'
VERTICAL = {0: '1', 1: '011', -1: '010', 2: '000011', -2: '000010',
            3: '0000011', -3: '0000010'}
UNCOMPRESSED_EXTENSION = '0000001111'


def run_code(length, black):
    """The code words for a run of ``length`` pixels (make-up codes first)."""
    if black:
        terminating, makeup = _BLACK_TERMINATING, _BLACK_MAKEUP
    else:
        terminating, makeup = _WHITE_TERMINATING, _WHITE_MAKEUP
    parts = []
    while length >= 2560:
        parts.append(_EXTENDED_MAKEUP[-1])
        length -= 2560
    if length >= 1792:
        parts.append(_EXTENDED_MAKEUP[(length - 1792) // 64])
        length %= 64
    elif length >= 64:
        parts.append(makeup[length // 64 - 1])
        length %= 64
    parts.append(terminating[length])
    return ''.join(parts)


def changes_from_pixels(pixels):
    """Changing elements of a row of 0 (white) / 1 (black) pixels."""
    changes = []
    colour = 0
    for column, value in enumerate(pixels):
        if value != colour:
            changes.append(column)
            colour = value
    return changes


def pixels_from_changes(changes, width):
    """The row of 0 (white) / 1 (black) pixels described by ``changes``."""
    pixels = [0] * width
    for start, end in zip(changes[0::2], list(changes[1::2]) + [width]):
        for column in range(start, end):
            pixels[column] = 1
    return pixels


def _find_b(reference, a0, colour_is_black, width):
    """b1 and b2 for the coding colour ``colour_is_black`` (T.4 4.2.1.3.1)."""
    for index, position in enumerate(reference):
        if position > a0 and (index % 2 == 0) != colour_is_black:
            following = reference[index + 1] if index + 1 < len(reference) \
                else width
            return position, following
    return width, width


def encode_row_1d(changes, width):
    """One modified-Huffman coded row (T.4, 4.1.1): alternating white and
    black runs, starting with white, until the row is full."""
    parts = []
    position = 0
    black = False
    for boundary in list(changes) + [width]:
        parts.append(run_code(boundary - position, black))
        position = boundary
        black = not black
    return ''.join(parts)


def encode_row_2d(changes, reference, width):
    """One two-dimensionally coded row (T.4 4.2, T.6 2.2)."""
    parts = []
    boundaries = list(changes) + [width, width]
    a0 = -1
    black = False
    while a0 < width:
        # a1: the next changing element right of a0 on the coding row
        a1 = width
        a2 = width
        for index, position in enumerate(changes):
            if position > a0 and (index % 2 == 0) != black:
                a1 = position
                a2 = boundaries[index + 1]
                break
        b1, b2 = _find_b(reference, a0, black, width)
        if b2 < a1:
            parts.append(PASS)
            a0 = b2
        elif abs(a1 - b1) <= 3:
            parts.append(VERTICAL[a1 - b1])
            a0 = a1
            black = not black
        else:
            start = max(a0, 0)
            parts.append(HORIZONTAL)
            parts.append(run_code(a1 - start, black))
            parts.append(run_code(a2 - a1, not black))
            a0 = a2
    return ''.join(parts)


def _pack(bits):
    bits += '0' * (-len(bits) % 8)
    if not bits:
        return b''
    return int(bits, 2).to_bytes(len(bits) // 8, 'big')


def encode_group4(rows, width, end_of_block=True, byte_align=False):
    """A Group 4 (T.6) stream; ``byte_align`` pads each row to a byte."""
    out = []
    length = 0
    reference = []
    for changes in rows:
        if byte_align and length % 8:
            pad = -length % 8
            out.append('0' * pad)
            length += pad
        text = encode_row_2d(changes, reference, width)
        out.append(text)
        length += len(text)
        reference = list(changes)
    if end_of_block:
        if byte_align and length % 8:
            out.append('0' * (-length % 8))
        out.append(EOL * 2)
    return _pack(''.join(out))


def encode_group3(rows, width, k=0, end_of_line=False, byte_align=False,
                  end_of_block=True):
    """A Group 3 stream: 1-D for ``k`` == 0, otherwise mixed 1-D and 2-D.

    ``k > 0`` codes every ``k``-th row one-dimensionally and the rows between
    two-dimensionally; every row then starts with a tag bit (1 for 1-D). With
    ``end_of_line`` each row is preceded by an EOL code and with
    ``byte_align`` filled with zero bits so that it starts on a byte
    boundary (the EOL, when present, then ends on one).
    """
    out = []
    length = 0
    reference = []
    for index, changes in enumerate(rows):
        one_dimensional = k <= 0 or index % k == 0
        text = ''
        if end_of_line:
            text += EOL
        if k > 0:
            text += '1' if one_dimensional else '0'
        if byte_align:
            tag = 1 if k > 0 else 0
            fill = -(length + len(text) - tag) % 8
            text = '0' * fill + text
        if one_dimensional:
            text += encode_row_1d(changes, width)
        else:
            text += encode_row_2d(changes, reference, width)
        out.append(text)
        length += len(text)
        reference = list(changes)
    if end_of_block:
        if byte_align and length % 8:
            out.append('0' * (-length % 8))
        out.append((EOL + ('1' if k > 0 else '')) * 6)
    return _pack(''.join(out))


class _Lcg(object):
    """A tiny deterministic generator, identical on every Python version."""

    def __init__(self, seed):
        self.state = seed & 0x7fffffff

    def below(self, limit):
        self.state = (self.state * 1103515245 + 12345) & 0x7fffffff
        return (self.state >> 8) % limit


def synthetic_text_page(width, height, seed=1):
    """Rows of a deterministic page that resembles scanned text.

    Bands of text lines separated by white margins; every line is a set of
    glyph strokes whose edges move by a pixel or two from row to row, so the
    Group 4 stream is dominated by vertical modes with some horizontal and
    pass modes, like a real scan.
    """
    rng = _Lcg(seed)
    rows = []
    margin = max(height // 20, 1)
    band = max(height // 120, 6)
    gap = max(band // 2, 2)
    rows.extend([] for _ in range(margin))
    while len(rows) < height - margin:
        strokes = []
        column = margin + rng.below(max(width // 40, 1))
        while column < width - margin:
            stroke = 1 + rng.below(max(width // 500, 3))
            strokes.append([column, min(column + stroke, width - 1)])
            column += stroke + 1 + rng.below(max(width // 250, 4))
        for _ in range(band):
            changes = []
            for edges in strokes:
                shift = rng.below(5)
                if shift == 0 and edges[0] > 0:
                    edges[0] -= 1
                elif shift == 1 and edges[0] + 1 < edges[1]:
                    edges[0] += 1
                shift = rng.below(5)
                if shift == 0 and edges[1] < width - 1:
                    edges[1] += 1
                elif shift == 1 and edges[0] + 1 < edges[1]:
                    edges[1] -= 1
                if changes and edges[0] <= changes[-1]:
                    continue
                changes.extend(edges)
            rows.append(changes)
        rows.extend([] for _ in range(gap))
    del rows[height:]
    rows.extend([] for _ in range(height - len(rows)))
    return rows
