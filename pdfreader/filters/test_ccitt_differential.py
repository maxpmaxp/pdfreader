"""Differential tests: the CCITT decoder against a frozen copy of its predecessor.

``test_ccitt_oracle`` is the decoder as it was before the table-driven rewrite.
Every stream below is decoded by both modules and the outcomes must be
identical: the same rows or the same exception type and message. The streams
are seeded and bounded: encoder output (ITU-T T.4 / T.6 reference encoder in
``benchmarks/ccitt_encoder.py``), damaged copies of it, random code word
sequences (including uncompressed mode and the odd codes) and random bytes.
"""
import hashlib
import os
import random
import signal
import unittest
from collections import Counter
from unittest import mock

from benchmarks import ccitt_encoder as enc

from . import ccittfax
from . import test_ccitt_oracle as oracle
from .test_ccittf_fax import encode_uncompressed, hang_backstop

# SHA-256 of the frozen predecessor of pdfreader/filters/ccittfax.py.
ORACLE_SHA256 = '6c02a93bb2ad736acc6e14bde74eefa463e5e12bf3f97f68be5e02da5d87f724'
ORACLE_HEADER_LINES = 6

# A larger or different sample for a local run:
#   PDFREADER_CCITT_FUZZ_SCALE=20 PDFREADER_CCITT_FUZZ_SEED=7 python -m unittest ...
SCALE = max(1, int(os.environ.get('PDFREADER_CCITT_FUZZ_SCALE', '1')))
SEED = int(os.environ.get('PDFREADER_CCITT_FUZZ_SEED', '0'))

CASE_SECONDS = 30
SMALL_WIDTHS = (1, 2, 3, 5, 7, 8, 9, 15, 16, 17, 31, 32, 33, 63, 64, 65, 100)
LARGE_WIDTHS = (200, 640, 1000, 1728, 2600, 5000, 20000)


def run(module, data, params):
    """The outcome of ``module.ccittfaxdecode``: rows, or the exception."""
    try:
        return ('rows', module.ccittfaxdecode(data, dict(params)))
    except AssertionError:
        raise  # the time backstop: fail at once, do not start the other decoder
    except Exception as error:  # the type and the message are compared
        return ('error', type(error).__qualname__, str(error))


class Differential(unittest.TestCase):

    def setUp(self):
        self.outcomes = Counter()

    def check(self, data, params, label=''):
        """Decode with both decoders and require identical outcomes."""
        with hang_backstop(CASE_SECONDS):
            expected = run(oracle, data, params)
            actual = run(ccittfax, data, params)
        self.outcomes[expected[0] if expected[0] == 'rows'
                      else expected[1] + ': ' + expected[2].split(' at bit')[0]
                      .split(' exceeds')[0][:40]] += 1
        if expected != actual:
            self.fail(
                'decoders differ{}\n  params {!r}\n  data   {}\n'
                '  oracle {!r}\n  actual {!r}'.format(
                    ' (' + label + ')' if label else '', params,
                    data[:300].hex() + ('...' if 300 < len(data) else ''),
                    _short(expected), _short(actual)))
        return expected


def _short(outcome):
    if outcome[0] == 'rows':
        return ('rows', len(outcome[1]), hashlib.sha1(outcome[1]).hexdigest())
    return outcome


# Random images ----------------------------------------------------------

def random_rows(rng, width, height):
    """Rows whose edges move a little from row to row, with new rows now and
    then, so that every coding mode is used."""
    rows = []
    previous = []
    for _ in range(height):
        style = rng.random()
        if style < 0.15:
            changes = []
        elif previous and style < 0.75:
            moved = set()
            for column in previous:
                column += rng.choice((-3, -2, -1, 0, 0, 0, 0, 1, 2, 3, 9))
                moved.add(min(max(column, 0), width - 1))
            changes = sorted(moved)
            if rng.random() < 0.3 and width > 1:
                changes = sorted(set(changes) | {rng.randrange(width)})
        else:
            count = rng.randrange(0, min(width, 14) + 1)
            changes = sorted(rng.sample(range(width), count))
        rows.append(changes)
        previous = changes
    return rows


def image_streams(rng, width, height):
    """(data, params) pairs of valid streams for one random image."""
    rows = random_rows(rng, width, height)
    cases = []
    for byte_align in (False, True):
        cases.append((
            enc.encode_group4(rows, width, byte_align=byte_align),
            {'K': -1, 'Columns': width, 'EncodedByteAlign': byte_align}))
    cases.append((
        enc.encode_group4(rows, width, end_of_block=False),
        {'K': -1, 'Columns': width, 'Rows': height}))
    for k in (0, 1, 3, 4):
        for end_of_line in (False, True):
            for byte_align in (False, True):
                data = enc.encode_group3(
                    rows, width, k=k, end_of_line=end_of_line,
                    byte_align=byte_align)
                cases.append((data, {
                    'K': k, 'Columns': width, 'EndOfLine': end_of_line,
                    'EncodedByteAlign': byte_align}))
    data = enc.encode_group3(rows, width, k=4, end_of_line=True,
                             end_of_block=False)
    cases.append((data, {'K': 4, 'Columns': width, 'Rows': height,
                         'EndOfBlock': False, 'EndOfLine': True}))
    return cases


def vary_params(rng, params, width, height):
    """The same stream with other (valid or odd) parameters."""
    params = dict(params)
    if rng.random() < 0.3:
        params['BlackIs1'] = True
    if rng.random() < 0.3:
        params['Rows'] = rng.choice((0, 1, height - 1, height, height + 3,
                                     -1))
    if rng.random() < 0.15:
        params['EndOfBlock'] = rng.random() < 0.5
    if rng.random() < 0.15:
        params['EndOfLine'] = rng.random() < 0.5
    if rng.random() < 0.15:
        params['EncodedByteAlign'] = rng.random() < 0.5
    if rng.random() < 0.2:
        params['DamagedRowsBeforeError'] = rng.choice((0, 1, 2, 5))
    if rng.random() < 0.15:
        params['Columns'] = max(1, width + rng.choice((-9, -1, 1, 8, 31)))
    if rng.random() < 0.05:
        params.pop('Columns', None)
    if rng.random() < 0.1:
        params['K'] = rng.choice((-2, -1, 0, 1, 2, 7))
    return params


# Damage -----------------------------------------------------------------

def damage(rng, data):
    """A damaged copy of ``data``: flips, cuts, insertions, truncation."""
    data = bytearray(data)
    for _ in range(rng.choice((1, 1, 2, 3, 8))):
        if not data:
            break
        kind = rng.randrange(7)
        position = rng.randrange(len(data))
        if kind == 0:
            data[position] ^= 1 << rng.randrange(8)
        elif kind == 1:
            data[position] = rng.randrange(256)
        elif kind == 2:
            del data[position:position + rng.randrange(1, 4)]
        elif kind == 3:
            data[position:position] = bytes(
                rng.randrange(256) for _ in range(rng.randrange(1, 4)))
        elif kind == 4:
            del data[position:]
        elif kind == 5:
            data[position:position] = b'\x00' * rng.randrange(1, 5)
        else:
            data[position:position] = b'\x00\x10' * rng.randrange(1, 3)
    return bytes(data)


# Random code word sequences --------------------------------------------

WHITE_RUNS = enc._WHITE_TERMINATING + enc._WHITE_MAKEUP
BLACK_RUNS = enc._BLACK_TERMINATING + enc._BLACK_MAKEUP
MODE_CODES = (
    enc.VERTICAL[0], enc.VERTICAL[1], enc.VERTICAL[-1], enc.VERTICAL[2],
    enc.VERTICAL[-2], enc.VERTICAL[3], enc.VERTICAL[-3], enc.PASS,
    enc.HORIZONTAL, enc.UNCOMPRESSED_EXTENSION,
    '0000001000', '0000001001', '0000001010', '0000001011', '0000001100',
    '0000001101', '0000001110',
)
UNCOMPRESSED_PATTERNS = ('1', '01', '001', '0001', '00001', '000001')
UNCOMPRESSED_EXITS = tuple(
    '0' * (6 + extra) + '1' + tag for extra in range(6) for tag in '01')


def run_code(rng, width):
    length = rng.choice((0, 1, 2, 3, 4, 5, 8, 17, 63, 64, 65, 130, 2560, 2561,
                         width - 1, width, width + 1, width // 2,
                         rng.randrange(0, 3 * width + 3)))
    return enc.run_code(max(length, 0), rng.random() < 0.5)


def code_tokens(rng, width, style):
    """Random bits made of valid code words in a random order."""
    parts = []
    for _ in range(rng.randrange(1, 45)):
        pick = rng.random()
        if pick < 0.05:
            parts.append(enc.EOL)
        elif pick < 0.07:
            parts.append(rng.choice(('0', '1', '00', '11', '0000000')))
        elif pick < 0.09:
            parts.append(enc.EOL * 2)
        elif style == 'g3':
            parts.append(rng.choice((WHITE_RUNS, BLACK_RUNS))[
                rng.randrange(len(WHITE_RUNS))])
        elif pick < 0.12:
            parts.append(rng.choice(UNCOMPRESSED_PATTERNS))
        elif pick < 0.14:
            parts.append(rng.choice(UNCOMPRESSED_EXITS))
        elif pick < 0.5 or style == 'g4v':
            parts.append(rng.choice(MODE_CODES[:7]))
        elif pick < 0.7:
            parts.append(enc.PASS)
        elif pick < 0.85:
            parts.append(enc.HORIZONTAL + run_code(rng, width) +
                         run_code(rng, width))
        else:
            parts.append(rng.choice(MODE_CODES))
        if style == 'g3d' and rng.random() < 0.1:
            parts.append(rng.choice('01'))
    return ''.join(parts)


def uncompressed_tokens(rng, width):
    """Group 4 code words with uncompressed mode segments in between."""
    parts = []
    for _ in range(rng.randrange(1, 12)):
        pick = rng.random()
        if pick < 0.5:
            pixels = ''.join(rng.choice('0001') for _ in range(
                rng.randrange(1, 2 * width + 3)))
            parts.append(encode_uncompressed(pixels, rng.choice('01')))
        elif pick < 0.8:
            parts.append(rng.choice(MODE_CODES[:7]))
        elif pick < 0.9:
            parts.append(enc.PASS)
        else:
            parts.append(enc.HORIZONTAL + run_code(rng, width) +
                         run_code(rng, width))
    return ''.join(parts)


def pack(bits):
    bits += '0' * (-len(bits) % 8)
    return int(bits, 2).to_bytes(len(bits) // 8, 'big') if bits else b''


def random_params(rng, width):
    params = {'Columns': width}
    kind = rng.random()
    if kind < 0.5:
        params['K'] = -1
    elif kind < 0.7:
        params['K'] = 0
    else:
        params['K'] = rng.choice((1, 2, 4, 8))
    for name in ('EncodedByteAlign', 'BlackIs1', 'EndOfLine'):
        if rng.random() < 0.3:
            params[name] = True
    if rng.random() < 0.4:
        params['EndOfBlock'] = rng.random() < 0.5
    if rng.random() < 0.3:
        params['Rows'] = rng.choice((1, 2, 3, 6, 100))
    if rng.random() < 0.3:
        params['DamagedRowsBeforeError'] = rng.choice((1, 2, 3))
    return params


class TestFrozenOracle(unittest.TestCase):

    def test_oracle_is_the_unmodified_predecessor(self):
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            'test_ccitt_oracle.py')
        with open(path, 'rb') as stream:
            content = stream.read().replace(b'\r\n', b'\n')
        lines = content.split(b'\n', ORACLE_HEADER_LINES)
        self.assertEqual(hashlib.sha256(lines[-1]).hexdigest(), ORACLE_SHA256)

    def test_modules_are_distinct(self):
        self.assertIsNot(oracle.ccittfaxdecode, ccittfax.ccittfaxdecode)


class TestDifferentialValidStreams(Differential):

    def test_encoded_images(self):
        rng = random.Random(270 + SEED)
        count = 0
        for _ in range(60 * SCALE):
            width = rng.choice(SMALL_WIDTHS)
            height = rng.randrange(1, 14)
            for data, params in image_streams(rng, width, height):
                self.check(data, params, 'valid')
                self.check(data, vary_params(rng, params, width, height),
                           'valid, odd parameters')
                count += 1
        for width in LARGE_WIDTHS:
            for data, params in image_streams(rng, width, 9):
                self.check(data, params, 'large')
                count += 1
        self.assertGreater(self.outcomes['rows'], 600)
        self.assertGreater(count, 600)

    def test_encoded_images_decode_to_the_source_pixels(self):
        rng = random.Random(271 + SEED)
        for width in (1, 9, 64, 100, 1000):
            rows = random_rows(rng, width, 11)
            expected = b''.join(
                pack(''.join(
                    '0' if pixel else '1'
                    for pixel in enc.pixels_from_changes(changes, width)))
                for changes in rows)
            for data, params in (
                    (enc.encode_group4(rows, width), {'K': -1}),
                    (enc.encode_group3(rows, width), {'K': 0}),
                    (enc.encode_group3(rows, width, k=4, end_of_line=True),
                     {'K': 4})):
                params['Columns'] = width
                self.assertEqual(
                    ccittfax.ccittfaxdecode(data, params), expected)
                self.assertEqual(
                    self.check(data, params), ('rows', expected))

    def test_big_page(self):
        rows = enc.synthetic_text_page(700, 300, seed=3)
        for data, params in (
                (enc.encode_group4(rows, 700), {'K': -1, 'Columns': 700}),
                (enc.encode_group3(rows, 700, k=4, end_of_line=True),
                 {'K': 4, 'Columns': 700}),
                (enc.encode_group3(rows, 700), {'K': 0, 'Columns': 700})):
            self.check(data, params, 'page')
            self.check(data, dict(params, BlackIs1=True, Rows=250), 'page')


class TestDifferentialCodeTables(Differential):
    """Every run length code word, in a one-dimensional row and in the
    horizontal mode of Group 4, against the frozen decoder and the pixels."""

    LENGTHS = sorted(
        set(range(0, 140)) | set(range(64, 2700, 64)) |
        {2559, 2560, 2561, 2623, 2624, 3000, 5000})

    def test_every_run_length_code_word(self):
        for length in self.LENGTHS:
            width = length + 3
            for white_first in (True, False):
                if length == 0 and not white_first:
                    continue  # a row does not end with an empty run
                runs = (length, 3) if white_first else (3, length)
                pixels = '1' * runs[0] + '0' * runs[1]
                expected = pack(pixels)
                colours = (False, True)
                codes = ''.join(
                    enc.run_code(run, black)
                    for run, black in zip(runs, colours))
                # a 1-D row, a Group 4 row and a 2-D row (tag bit 0) of
                # Group 3, the last two in the horizontal mode
                for data, params in (
                        (pack(codes), {'K': 0, 'Columns': width}),
                        (pack(enc.HORIZONTAL + codes),
                         {'K': -1, 'Columns': width, 'Rows': 1}),
                        (pack('0' + enc.HORIZONTAL + codes),
                         {'K': 3, 'Columns': width, 'Rows': 1,
                          'EndOfBlock': False})):
                    self.assertEqual(
                        self.check(data, params, 'run {}'.format(length)),
                        ('rows', expected))

    def test_every_code_word_is_prefix_free_and_decodes_to_its_own_run(self):
        tables = ccittfax._tables()
        for table, codes in ((tables.white, enc.WHITE_CODES),
                             (tables.black, enc.BLACK_CODES)):
            self.assertEqual(len(table), 8192)
            for run, bits in codes.items():
                window = int(bits, 2) << (13 - len(bits))
                self.assertEqual(table[window], run << 4 | len(bits))
                self.assertEqual(
                    table[window + (1 << (13 - len(bits))) - 1],
                    run << 4 | len(bits))


class TestDifferentialDamagedStreams(Differential):

    def test_damaged_encoder_output(self):
        rng = random.Random(272 + SEED)
        for _ in range(120 * SCALE):
            width = rng.choice(SMALL_WIDTHS)
            height = rng.randrange(1, 10)
            streams = image_streams(rng, width, height)
            for data, params in rng.sample(streams, 5):
                params = vary_params(rng, params, width, height)
                if rng.random() < 0.3:
                    params['EndOfLine'] = True
                    params['DamagedRowsBeforeError'] = rng.choice((1, 2, 4))
                for _ in range(3):
                    self.check(damage(rng, data), params, 'damaged')
        self.assertGreater(self.outcomes['rows'], 300)
        self.assertGreater(len(self.outcomes), 8)

    def test_truncation_at_every_byte(self):
        rng = random.Random(273 + SEED)
        for width in (9, 40):
            rows = random_rows(rng, width, 6)
            for data, params in image_streams(rng, width, 6)[:8:2] + \
                    image_streams(rng, width, 6)[8:12]:
                for cut in range(len(data) + 1):
                    self.check(data[:cut], params, 'cut {}'.format(cut))
            del rows

    def test_truncation_at_every_bit(self):
        rng = random.Random(274 + SEED)
        rows = random_rows(rng, 17, 5)
        streams = [
            (enc.encode_group4(rows, 17), {'K': -1, 'Columns': 17}),
            (enc.encode_group3(rows, 17), {'K': 0, 'Columns': 17}),
            (enc.encode_group3(rows, 17, k=3, end_of_line=True),
             {'K': 3, 'Columns': 17}),
            (enc.encode_group3(rows, 17, end_of_line=True),
             {'K': 0, 'Columns': 17, 'EndOfLine': True,
              'DamagedRowsBeforeError': 2}),
        ]
        for data, params in streams:
            bits = bin(int.from_bytes(data, 'big'))[2:].zfill(len(data) * 8)
            for cut in range(len(bits) + 1):
                for fill in ('0', '1'):
                    prefix = bits[:cut]
                    self.check(pack(prefix + fill * (-len(prefix) % 8)),
                               params, 'bit cut {}'.format(cut))


class TestDifferentialCodeWordSequences(Differential):

    def run_family(self, seed, style, count):
        rng = random.Random(seed + SEED)
        for _ in range(count * SCALE):
            width = rng.choice(SMALL_WIDTHS + SMALL_WIDTHS[:6] * 2 +
                               LARGE_WIDTHS[:2])
            params = random_params(rng, width)
            if style == 'g4':
                params['K'] = -1
            elif style == 'g3':
                params['K'] = 0
            bits = code_tokens(rng, width, style)
            if style == 'g4v':
                params['K'] = -1
            if rng.random() < 0.4:
                bits = enc.EOL + bits
            data = pack(bits)
            self.check(data, params, style)
            if rng.random() < 0.3:
                self.check(damage(rng, data), params, style + ' damaged')

    def test_group4_code_words(self):
        self.run_family(275, 'g4', 1500)
        self.assertGreater(self.outcomes['rows'], 100)
        self.assertGreater(len(self.outcomes), 4)

    def test_group4_uncompressed_mode_segments(self):
        rng = random.Random(282 + SEED)
        for _ in range(1500 * SCALE):
            width = rng.choice((1, 2, 3, 4, 5, 6, 7, 8, 9, 16, 17, 33))
            params = {'K': -1, 'Columns': width}
            for name in ('EncodedByteAlign', 'BlackIs1'):
                if rng.random() < 0.4:
                    params[name] = True
            if rng.random() < 0.4:
                params['Rows'] = rng.choice((1, 2, 3, 5, 9))
            data = pack(uncompressed_tokens(rng, width))
            self.check(data, params, 'uncompressed')
            if rng.random() < 0.3:
                self.check(damage(rng, data), params, 'uncompressed damaged')
        self.assertGreater(self.outcomes['rows'], 600)

    def test_group4_vertical_heavy_code_words(self):
        self.run_family(276, 'g4v', 1200)
        self.assertGreater(self.outcomes['rows'], 100)

    def test_group3_one_dimensional_code_words(self):
        self.run_family(277, 'g3', 1200)
        self.assertGreater(self.outcomes['rows'], 20)

    def test_group3_two_dimensional_code_words(self):
        self.run_family(278, 'g3d', 1500)
        self.assertGreater(len(self.outcomes), 4)

    def test_random_bytes(self):
        rng = random.Random(279 + SEED)
        alphabets = (
            bytes(range(256)), b'\x00\xff', b'\x00\x00\x00\x01\x10\x80',
            b'\x00\x01', b'\xaa\x55\x00', b'\x00\x00\x00\x00\x00\x00\x01',
        )
        for _ in range(1500 * SCALE):
            alphabet = rng.choice(alphabets)
            size = rng.randrange(0, 40)
            data = bytes(rng.choice(alphabet) for _ in range(size))
            width = rng.choice(SMALL_WIDTHS)
            self.check(data, random_params(rng, width), 'random bytes')
        self.assertGreater(len(self.outcomes), 5)

    def test_long_runs_of_zero_bits(self):
        rng = random.Random(280 + SEED)
        for zeros in (0, 5, 6, 10, 11, 12, 23, 24, 25, 40, 64, 200):
            for tail in ('', '1', '11', '01', '000000000001', '0001'):
                for lead in ('', '1', '0110', enc.EOL):
                    data = pack(lead + '0' * zeros + tail)
                    for params in (
                            {'K': -1, 'Columns': 8},
                            {'K': 0, 'Columns': 8},
                            {'K': 0, 'Columns': 8, 'EndOfLine': True,
                             'DamagedRowsBeforeError': 3},
                            {'K': 3, 'Columns': 8, 'EncodedByteAlign': True},
                            random_params(rng, 8)):
                        self.check(data, params, 'zeros')


class TestDifferentialLimits(Differential):

    def with_limits(self, **limits):
        patches = []
        for module in (ccittfax, oracle):
            for name, value in limits.items():
                patches.append(mock.patch.object(module, name, value))
        return _all(patches)

    def test_pixel_and_row_limits(self):
        rng = random.Random(281 + SEED)
        for limits in ({'MAX_PIXELS': 80}, {'MAX_PIXELS': 1},
                       {'MAX_ROWS': 3}, {'MAX_ROWS': 10, 'MAX_PIXELS': 500},
                       {'MAX_COLUMNS': 20}, {'MAX_COLUMNS': 1}):
            with self.with_limits(**limits):
                for _ in range(60 * SCALE):
                    width = rng.choice((1, 3, 8, 9, 20, 21))
                    for data, params in rng.sample(
                            image_streams(rng, width, rng.randrange(1, 14)),
                            4):
                        self.check(data, params, repr(limits))
                for _ in range(80 * SCALE):
                    width = rng.choice((1, 8, 20))
                    bits = code_tokens(rng, width, rng.choice(
                        ('g4', 'g4v', 'g3', 'g3d')))
                    self.check(pack(bits), random_params(rng, width),
                               repr(limits))
        self.assertGreater(self.outcomes['CCITTG4Parser.InvalidData: '
                                         'CCITT image is too large'], 20)

    def test_limits_are_checked_at_the_limit(self):
        for rows in (1, 9, 10, 11):
            for k in (-1, 0, 4):
                data = pack('1' * rows if k < 0 else
                            ('1' + enc.run_code(8, False) +
                             '01' * (rows - 1)) if k else
                            enc.run_code(8, False) * rows)
                with self.with_limits(MAX_ROWS=10):
                    self.check(data, {'K': k, 'Columns': 8,
                                      'EndOfBlock': False}, 'rows')
                with self.with_limits(MAX_PIXELS=80):
                    self.check(data, {'K': k, 'Columns': 8,
                                      'EndOfBlock': False}, 'pixels')

    def test_columns(self):
        for width in (0, 1, 2, ccittfax.MAX_COLUMNS - 1, ccittfax.MAX_COLUMNS,
                      ccittfax.MAX_COLUMNS + 1, -5):
            for k in (-1, 0, 2):
                self.check(b'\xff\x00', {'K': k, 'Columns': width}, 'cols')
        for params in ({'K': -1}, {'K': 0}, {}, {'Columns': None},
                       {'Columns': 8, 'K': None}, {'Columns': '8'},
                       {'Columns': 8.0, 'K': 0}, {'Columns': 8, 'K': 'x'},
                       {'Columns': 8, 'Rows': 'x'},
                       {'Columns': 8, 'Rows': 2.5, 'K': -1},
                       {'Columns': 8, 'DamagedRowsBeforeError': None},
                       {'Columns': 8, 'DamagedRowsBeforeError': 'a'}):
            for data in (b'', b'\x00', b'\xff\xff', b'\x80\x00\x10',
                         pack(enc.run_code(8, False) * 2)):
                self.check(data, params, 'odd parameter types')


def _all(patches):
    import contextlib
    stack = contextlib.ExitStack()
    for patch in patches:
        stack.enter_context(patch)
    return stack


class TestDifferentialTimeBound(unittest.TestCase):
    """Each case is bounded; a decoder that stops terminating fails."""

    def test_backstop_is_armed(self):
        if not hasattr(signal, 'SIGALRM'):  # pragma: no cover
            self.skipTest('SIGALRM is not available')
        with self.assertRaises(AssertionError):
            with hang_backstop(1):
                signal.pause()
