import contextlib
import signal
import unittest
from unittest import mock

from . import ccittfax
from .ccittfax import CCITTG3Parser, CCITTG4Parser, ccittfaxdecode


EOL = '000000000001'
WHITE = {
    0: '00110101',
    2: '0111',
    4: '1011',
    5: '1100',
    8: '10011',
    1728: '010011011',
    1792: '00000001000',
}
BLACK = {
    2: '11',
    5: '0011',
    8: '000101',
}


def pack_bits(bits):
    padding = (8 - len(bits) % 8) % 8
    bits += '0' * padding
    return bytes(int(bits[index:index + 8], 2)
                 for index in range(0, len(bits), 8))

##  Test cases
##


class TestCCITTG4Parser(unittest.TestCase):

    @staticmethod
    def get_parser(bits):
        parser = CCITTG4Parser(len(bits))
        parser._curline = [int(c) for c in bits]
        parser._reset_line()
        return parser

    def test_b1(self):
        parser = self.get_parser('00000')
        parser._do_vertical(0)
        self.assertEqual(parser._curpos, 0)

    def test_b2(self):
        parser = self.get_parser('10000')
        parser._do_vertical(-1)
        self.assertEqual(parser._curpos, 0)

    def test_b3(self):
        parser = self.get_parser('000111')
        parser._do_pass()
        self.assertEqual(parser._curpos, 3)
        self.assertEqual(parser._get_bits(), '111')

    def test_b4(self):
        parser = self.get_parser('00000')
        parser._do_vertical(+2)
        self.assertEqual(parser._curpos, 2)
        self.assertEqual(parser._get_bits(), '11')

    def test_b5(self):
        parser = self.get_parser('11111111100')
        parser._do_horizontal(0, 3)
        self.assertEqual(parser._curpos, 3)
        parser._do_vertical(1)
        self.assertEqual(parser._curpos, 10)
        self.assertEqual(parser._get_bits(), '0001111111')

    def test_e1(self):
        parser = self.get_parser('10000')
        parser._do_vertical(0)
        self.assertEqual(parser._curpos, 1)
        parser._do_vertical(0)
        self.assertEqual(parser._curpos, 5)
        self.assertEqual(parser._get_bits(), '10000')

    def test_e2(self):
        parser = self.get_parser('10011')
        parser._do_vertical(0)
        self.assertEqual(parser._curpos, 1)
        parser._do_vertical(2)
        self.assertEqual(parser._curpos, 5)
        self.assertEqual(parser._get_bits(), '10000')

    def test_e3(self):
        parser = self.get_parser('011111')
        parser._color = 0
        parser._do_vertical(0)
        self.assertEqual(parser._color, 1)
        self.assertEqual(parser._curpos, 1)
        parser._do_vertical(-2)
        self.assertEqual(parser._color, 0)
        self.assertEqual(parser._curpos, 4)
        parser._do_vertical(0)
        self.assertEqual(parser._curpos, 6)
        self.assertEqual(parser._get_bits(), '011100')

    def test_e4(self):
        parser = self.get_parser('10000')
        parser._do_vertical(0)
        self.assertEqual(parser._curpos, 1)
        parser._do_vertical(-2)
        self.assertEqual(parser._curpos, 3)
        parser._do_vertical(0)
        self.assertEqual(parser._curpos, 5)
        self.assertEqual(parser._get_bits(), '10011')

    def test_e5(self):
        parser = self.get_parser('011000')
        parser._color = 0
        parser._do_vertical(0)
        self.assertEqual(parser._curpos, 1)
        parser._do_vertical(3)
        self.assertEqual(parser._curpos, 6)
        self.assertEqual(parser._get_bits(), '011111')

    def test_e6(self):
        parser = self.get_parser('11001')
        parser._do_pass()
        self.assertEqual(parser._curpos, 4)
        parser._do_vertical(0)
        self.assertEqual(parser._curpos, 5)
        self.assertEqual(parser._get_bits(), '11111')

    def test_e7(self):
        parser = self.get_parser('0000000000')
        parser._curpos = 2
        parser._color = 1
        parser._do_horizontal(2, 6)
        self.assertEqual(parser._curpos, 10)
        self.assertEqual(parser._get_bits(), '1111000000')

    def test_e8(self):
        parser = self.get_parser('001100000')
        parser._curpos = 1
        parser._color = 0
        parser._do_vertical(0)
        self.assertEqual(parser._curpos, 2)
        parser._do_horizontal(7, 0)
        self.assertEqual(parser._curpos, 9)
        self.assertEqual(parser._get_bits(), '101111111')

    def test_m1(self):
        parser = self.get_parser('10101')
        parser._do_pass()
        self.assertEqual(parser._curpos, 2)
        parser._do_pass()
        self.assertEqual(parser._curpos, 4)
        self.assertEqual(parser._get_bits(), '1111')

    def test_m2(self):
        parser = self.get_parser('101011')
        parser._do_vertical(-1)
        parser._do_vertical(-1)
        parser._do_vertical(1)
        parser._do_horizontal(1, 1)
        self.assertEqual(parser._get_bits(), '011101')

    def test_m3(self):
        parser = self.get_parser('10111011')
        parser._do_vertical(-1)
        parser._do_pass()
        parser._do_vertical(1)
        parser._do_vertical(1)
        self.assertEqual(parser._get_bits(), '00000001')


class TestCCITTG3Decoder(unittest.TestCase):

    def test_decodes_multiple_rows_and_column_padding(self):
        data = pack_bits(
            WHITE[5] + WHITE[0] + BLACK[5] + WHITE[5]
        )

        decoded = ccittfaxdecode(data, {
            'K': 0,
            'Columns': 5,
            'Rows': 2,
            'EndOfBlock': False,
        })

        self.assertEqual(decoded, b'\xf8\x00')

    def test_decodes_makeup_and_terminating_codes(self):
        data = pack_bits(WHITE[1728] + WHITE[0])

        decoded = ccittfaxdecode(data, {
            'K': 0,
            'Columns': 1728,
            'Rows': 1,
            'EndOfBlock': False,
        })

        self.assertEqual(decoded, b'\xff' * 216)

    def test_honors_encoded_byte_alignment(self):
        first_row = WHITE[8]
        second_row = WHITE[0] + BLACK[8]
        data = pack_bits(first_row + '000' + second_row)

        decoded = ccittfaxdecode(data, {
            'K': 0,
            'Columns': 8,
            'Rows': 2,
            'EndOfBlock': False,
            'EncodedByteAlign': True,
        })

        self.assertEqual(decoded, b'\xff\x00')

    def test_byte_alignment_does_not_create_a_false_end_of_line(self):
        row = WHITE[1792] + WHITE[0]
        data = pack_bits(row + '00000' + row)

        decoded = ccittfaxdecode(data, {
            'K': 0,
            'Columns': 1792,
            'Rows': 2,
            'EndOfBlock': False,
            'EncodedByteAlign': True,
        })

        self.assertEqual(decoded, b'\xff' * 448)

    def test_aligns_row_data_after_end_of_line(self):
        data = pack_bits('0000' + EOL + WHITE[5] + EOL + WHITE[5])
        for end_of_line in (False, True):
            decoded = ccittfaxdecode(data, {
                'K': 0,
                'Columns': 5,
                'Rows': 2,
                'EndOfBlock': False,
                'EndOfLine': end_of_line,
                'EncodedByteAlign': True,
            })

            self.assertEqual(decoded, b'\xf8\xf8')

    def test_honors_black_is_one(self):
        data = pack_bits(WHITE[0] + BLACK[8])
        params = {
            'K': 0,
            'Columns': 8,
            'Rows': 1,
            'EndOfBlock': False,
        }

        self.assertEqual(ccittfaxdecode(data, params), b'\x00')
        params['BlackIs1'] = True
        self.assertEqual(ccittfaxdecode(data, params), b'\xff')

    def test_accepts_optional_and_required_end_of_line_codes(self):
        data = pack_bits(
            '000' + EOL + WHITE[8] + EOL + WHITE[0] + BLACK[8]
        )
        params = {
            'K': 0,
            'Columns': 8,
            'Rows': 2,
            'EndOfBlock': False,
        }

        self.assertEqual(ccittfaxdecode(data, params), b'\xff\x00')
        params['EndOfLine'] = True
        self.assertEqual(ccittfaxdecode(data, params), b'\xff\x00')

    def test_requires_end_of_line_when_requested(self):
        data = pack_bits(WHITE[8])

        with self.assertRaises(CCITTG3Parser.InvalidData):
            ccittfaxdecode(data, {
                'K': 0,
                'Columns': 8,
                'Rows': 1,
                'EndOfBlock': False,
                'EndOfLine': True,
            })

    def test_recovers_a_damaged_row_from_the_previous_row(self):
        data = pack_bits(
            EOL + WHITE[8] + EOL + '11111111' +
            EOL + WHITE[0] + BLACK[8]
        )

        decoded = ccittfaxdecode(data, {
            'K': 0,
            'Columns': 8,
            'Rows': 3,
            'EndOfBlock': False,
            'EndOfLine': True,
            'DamagedRowsBeforeError': 1,
        })

        self.assertEqual(decoded, b'\xff\xff\x00')

    def test_damage_recovery_restarts_at_the_row_boundary(self):
        data = pack_bits(
            EOL + WHITE[5] + EOL + WHITE[0] + BLACK[8] + EOL
        )

        decoded = ccittfaxdecode(data, {
            'K': 0,
            'Columns': 8,
            'Rows': 2,
            'EndOfBlock': False,
            'EndOfLine': True,
            'DamagedRowsBeforeError': 1,
        })

        self.assertEqual(decoded, b'\xff\x00')

    def test_replaces_consecutive_damaged_rows_with_white(self):
        data = pack_bits(
            EOL + WHITE[0] + BLACK[8] +
            EOL + '11111111' + EOL + '11111111' + EOL
        )

        decoded = ccittfaxdecode(data, {
            'K': 0,
            'Columns': 8,
            'Rows': 3,
            'EndOfBlock': False,
            'EndOfLine': True,
            'DamagedRowsBeforeError': 2,
        })

        self.assertEqual(decoded, b'\x00\x00\xff')

    def test_rejects_damage_beyond_the_tolerance(self):
        data = pack_bits(
            EOL + WHITE[8] + EOL + '11111111' +
            EOL + '11111111' + EOL
        )

        with self.assertRaises(CCITTG3Parser.InvalidData):
            ccittfaxdecode(data, {
                'K': 0,
                'Columns': 8,
                'Rows': 3,
                'EndOfBlock': False,
                'EndOfLine': True,
                'DamagedRowsBeforeError': 1,
            })

    def test_return_to_control_overrides_rows(self):
        data = pack_bits(
            EOL + WHITE[8] + EOL + WHITE[0] + BLACK[8] +
            EOL * 6 + '11111111'
        )

        decoded = ccittfaxdecode(data, {
            'K': 0,
            'Columns': 8,
            'Rows': 1,
            'EndOfBlock': True,
        })

        self.assertEqual(decoded, b'\xff\x00')

    def test_rejects_truncated_and_malformed_rows(self):
        for bits in (WHITE[5], '000000000000'):
            with self.subTest(bits=bits):
                with self.assertRaises(CCITTG3Parser.InvalidData):
                    ccittfaxdecode(pack_bits(bits), {
                        'K': 0,
                        'Columns': 8,
                        'Rows': 1,
                        'EndOfBlock': False,
                    })

    def test_defaults_to_group3(self):
        decoded = ccittfaxdecode(pack_bits(WHITE[8]), {
            'Columns': 8,
        })

        self.assertEqual(decoded, b'\xff')

    def test_group4_output_is_unchanged(self):
        data = pack_bits('1')

        self.assertEqual(
            ccittfaxdecode(data, {'K': -1, 'Columns': 8}),
            b'\xff',
        )
        self.assertEqual(
            ccittfaxdecode(data, {
                'K': -1,
                'Columns': 8,
                'BlackIs1': True,
            }),
            b'\x00',
        )

    def test_negative_k_selects_group4(self):
        data = pack_bits('1')

        self.assertEqual(
            ccittfaxdecode(data, {'K': -2, 'Columns': 8}), b'\xff')


class TestCCITTMixedGroup3(unittest.TestCase):
    """K > 0: 1-D rows tagged 1 and 2-D rows tagged 0 (ITU-T T.4, 4.2)."""

    ROW1 = '1' + WHITE[2] + BLACK[2] + WHITE[4]  # 1-D: 11001111
    ROW2 = '0' + '0001' + '000010' + '1'  # pass, V-2, V0: 11111100
    ROW3 = '0' + '001' + WHITE[0] + BLACK[8]  # horizontal: 00000000
    EXPECTED = b'\xcf\xfc\x00'
    RTC = (EOL + '1') * 6

    def decode(self, bits, **params):
        defaults = {'K': 4, 'Columns': 8}
        defaults.update(params)
        return ccittfaxdecode(pack_bits(bits), defaults)

    def test_decodes_rows_with_end_of_line_and_return_to_control(self):
        bits = (EOL + self.ROW1 + EOL + self.ROW2 + EOL + self.ROW3 +
                self.RTC)

        self.assertEqual(self.decode(bits), self.EXPECTED)
        self.assertEqual(self.decode(bits, EndOfLine=True), self.EXPECTED)
        self.assertEqual(self.decode(bits, K=1), self.EXPECTED)

    def test_decodes_rows_without_end_of_line_codes(self):
        bits = self.ROW1 + self.ROW2 + self.ROW3

        self.assertEqual(
            self.decode(bits, Rows=3, EndOfBlock=False), self.EXPECTED)

    def test_end_of_block_without_rows_stops_decoding(self):
        bits = EOL + self.ROW1 + EOL + self.ROW2 + self.RTC + '1' * 20

        self.assertEqual(self.decode(bits), b'\xcf\xfc')

    def test_honors_black_is_one(self):
        bits = EOL + self.ROW1 + EOL + self.ROW2 + self.RTC

        self.assertEqual(
            self.decode(bits, BlackIs1=True), b'\x30\x03')

    def test_first_row_coded_two_dimensionally_uses_a_white_reference(self):
        bits = EOL + self.ROW3 + self.RTC

        self.assertEqual(self.decode(bits), b'\x00')

    def test_rejects_invalid_two_dimensional_rows(self):
        for row in (
                '0' + '0000001111',  # uncompressed-mode extension
                '0' + '0000011',  # V+3 beyond the end of a white row
                '0' + '001' + WHITE[5] + BLACK[5],  # runs exceed 8 columns
                '0' + '001',  # truncated horizontal mode
        ):
            with self.subTest(row=row):
                with self.assertRaises(CCITTG3Parser.InvalidData):
                    self.decode(EOL + row, Rows=1, EndOfBlock=False)

    def test_matches_independent_tiff_group3_2d_writer(self):
        try:
            import io
            from PIL import Image
        except ImportError:  # pragma: no cover
            self.skipTest('Pillow is not available')

        def image(width, height, seed):
            state = seed
            pixels = []
            for y in range(height):
                row = []
                while len(row) < width:
                    state = (state * 1103515245 + 12345) & 0x7fffffff
                    row.extend([(state >> 16) & 1] * (1 + (state >> 20) % 9))
                row = row[:width]
                if y and (state >> 8) & 1:
                    row = pixels[-1]
                pixels.append(row)
            result = Image.new('1', (width, height), 1)
            result.putdata([v for row in pixels for v in row])
            return result

        for byte_align_option in (0, 4):
            for width, height in ((1, 3), (9, 17), (130, 25), (1800, 6)):
                with self.subTest(width=width, height=height,
                                  byte_align=byte_align_option):
                    out = io.BytesIO()
                    image(width, height, width + height).save(
                        out, 'TIFF', compression='group3',
                        tiffinfo={292: 1 | byte_align_option, 278: height})
                    raw = out.getvalue()
                    tiff = Image.open(io.BytesIO(raw))
                    offsets, counts = tiff.tag_v2[273], tiff.tag_v2[279]
                    if not isinstance(offsets, tuple):
                        offsets, counts = (offsets,), (counts,)
                    strips = b''.join(raw[o:o + c]
                                      for o, c in zip(offsets, counts))
                    expected = tiff.convert('1').tobytes()
                    for extra in ({}, {'Rows': height}):
                        params = {
                            'K': 4, 'Columns': width, 'BlackIs1': True,
                            'EncodedByteAlign': bool(byte_align_option),
                        }
                        params.update(extra)
                        self.assertEqual(
                            ccittfaxdecode(strips, params), expected)


# Hang backstop only.  Resource-limit behaviour is asserted deterministically
# (decoded sizes, row counters); this alarm exists so that a decoder that never
# terminates fails the test instead of blocking CI.  It is far above the
# slowest observed run (seconds, even under coverage tracing on a busy runner)
# and must never be tightened into a speed assertion.
HANG_BACKSTOP_SECONDS = 120


@contextlib.contextmanager
def hang_backstop(seconds=HANG_BACKSTOP_SECONDS):
    """Fail instead of hanging when the decoder never finishes (POSIX only)."""
    if not hasattr(signal, 'SIGALRM'):  # pragma: no cover
        yield
        return

    def expired(signum, frame):
        raise AssertionError('decoding took longer than {} s'.format(seconds))

    previous = signal.signal(signal.SIGALRM, expired)
    signal.alarm(seconds)
    try:
        yield
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, previous)




class TestCCITTResourceLimits(unittest.TestCase):

    WIDE = 99840  # 39 * 2560: a 1-D row of 39 make-up codes + terminating 0

    def test_identical_two_dimensional_rows_are_cheap(self):
        first = '1' + '000000011111' * 39 + WHITE[0]
        data = pack_bits(first + '01' * 1000)

        with hang_backstop():
            decoded = ccittfaxdecode(data, {'K': 1, 'Columns': self.WIDE})

        self.assertEqual(len(decoded), 1001 * (self.WIDE // 8))
        self.assertEqual(set(decoded), {255})

    def test_group4_repeated_rows_are_cheap(self):
        data = pack_bits('1' * 400)

        with hang_backstop():
            decoded = ccittfaxdecode(data, {'K': -1, 'Columns': self.WIDE})

        self.assertEqual(len(decoded), 400 * (self.WIDE // 8))

    def test_wide_legitimate_rows_still_decode(self):
        width = 20000
        data = pack_bits('1' * 3)

        decoded = ccittfaxdecode(data, {'K': -1, 'Columns': width})

        self.assertEqual(decoded, b'\xff' * (3 * 2500))

    def test_columns_are_limited(self):
        for params in ({'K': -1}, {'K': 0}, {'K': 3}):
            with self.subTest(params=params):
                params = dict(params, Columns=ccittfax.MAX_COLUMNS + 1)
                with self.assertRaises(CCITTG4Parser.InvalidData):
                    ccittfaxdecode(b'\xff', params)

    def test_limits_cover_the_largest_real_pages(self):
        # A0 at 600 dpi is about 19866 x 28087 pixels.
        self.assertEqual(ccittfax.MAX_COLUMNS, 131072)
        self.assertEqual(ccittfax.MAX_ROWS, 1 << 20)
        self.assertEqual(ccittfax.MAX_PIXELS, 1 << 30)
        self.assertGreater(ccittfax.MAX_PIXELS, 19866 * 28087)
        self.assertGreater(ccittfax.MAX_ROWS, 28087)

    def test_large_blank_page_decodes(self):
        columns, rows = 19866, 28087

        with hang_backstop():
            decoded = ccittfaxdecode(pack_bits('1' * rows),
                                     {'K': -1, 'Columns': columns})

        self.assertEqual(len(decoded), rows * ((columns + 7) // 8))

    def test_pixel_limit_rejects_oversized_images(self):
        for k, prefix, repeat in ((-1, '', '1'), (4, '1' + WHITE[8], '01')):
            with self.subTest(k=k):
                with mock.patch.object(ccittfax, 'MAX_PIXELS', 80):
                    decoded = ccittfaxdecode(
                        pack_bits(prefix + repeat * 9),
                        {'K': k, 'Columns': 8, 'EndOfBlock': False})
                    self.assertEqual(len(decoded), 10 if k > 0 else 9)
                    with self.assertRaises(CCITTG4Parser.InvalidData):
                        ccittfaxdecode(
                            pack_bits(prefix + repeat * 11),
                            {'K': k, 'Columns': 8, 'EndOfBlock': False})

    def test_row_limit_rejects_oversized_images(self):
        for k, prefix, repeat in ((-1, '', '1'), (4, '1' + '000111', '01')):
            first_rows = 1 if prefix else 0
            with self.subTest(k=k):
                with mock.patch.object(ccittfax, 'MAX_ROWS', 10):
                    ccittfaxdecode(
                        pack_bits(prefix + repeat * (10 - first_rows)),
                        {'K': k, 'Columns': 1, 'EndOfBlock': False})
                    with self.assertRaises(CCITTG4Parser.InvalidData):
                        ccittfaxdecode(
                            pack_bits(prefix + repeat * (11 - first_rows)),
                            {'K': k, 'Columns': 1, 'EndOfBlock': False})

    def test_one_column_row_bomb_is_rejected_after_bounded_work(self):
        limit = 2048
        # Every input bit is a complete one-pixel row, so this input holds 64
        # times more rows than the limit allows.
        data = b'\xff' * (limit * 8)
        rows_output = []
        output_line = ccittfax.CCITTFaxDecoder.output_line

        def counting_output_line(decoder, y, bits):
            rows_output.append(y)
            return output_line(decoder, y, bits)

        with mock.patch.object(ccittfax, 'MAX_ROWS', limit), \
                mock.patch.object(ccittfax.CCITTFaxDecoder, 'output_line',
                                  counting_output_line), \
                hang_backstop():
            with self.assertRaises(CCITTG4Parser.InvalidData):
                ccittfaxdecode(data, {'K': -1, 'Columns': 1})

        # The decoder stopped at the row limit instead of walking the input.
        self.assertGreater(len(rows_output), 0)
        self.assertLessEqual(len(rows_output), limit + 1)

    def test_one_column_rows_do_not_cost_an_object_each(self):
        data = b'\xff' * 4096

        with hang_backstop():
            parser = ccittfax.CCITTFaxDecoder(1)
            parser.feedbytes(data)
            decoded = parser.close()

        self.assertEqual(len(decoded), 4096 * 8)
        self.assertIsInstance(parser._rows, bytearray)

    def test_non_positive_rows_mean_no_limit(self):
        data = pack_bits('1' * 5)

        for rows in (0, -1, -100):
            with self.subTest(rows=rows):
                self.assertEqual(
                    ccittfaxdecode(data, {'K': -1, 'Columns': 8,
                                          'Rows': rows}),
                    b'\xff' * 5)
        g3 = pack_bits(WHITE[8] * 3)
        self.assertEqual(
            ccittfaxdecode(g3, {'K': 0, 'Columns': 8, 'Rows': -1,
                                'EndOfBlock': False}),
            b'\xff' * 3)

    def test_group4_rows_parameter_limits_the_output(self):
        data = pack_bits('1' * 5)

        self.assertEqual(
            ccittfaxdecode(data, {'K': -1, 'Columns': 8, 'Rows': 2}),
            b'\xff\xff')
        self.assertEqual(
            ccittfaxdecode(data, {'K': -1, 'Columns': 8}), b'\xff' * 5)


def encode_uncompressed(pixels, tag):
    """ Code words that spell a run of pixels in uncompressed mode, written from
        ITU-T T.6, Table 4, and not from the decoder. ``pixels`` is a string of
        1 (black) and 0 (white), ``tag`` the colour of the run that follows the
        exit code, '1' for black and '0' for white.

        Image patterns: 1, 01, 001, 0001 and 00001 (a white run of up to four
        pixels and one black pixel) are sent as they are, 00000 as 000001.
        Exit codes: 0000001T, and 00000001T, 000000001T, 0000000001T,
        00000000001T when they carry one to four white pixels (every added zero
        is one white pixel) """
    bits = '0000001111'  # the entrance to uncompressed mode
    while pixels:
        zeros = len(pixels) - len(pixels.lstrip('0'))
        if zeros >= 5:
            bits += '000001'
            pixels = pixels[5:]
        elif zeros < len(pixels):
            bits += '0' * zeros + '1'
            pixels = pixels[zeros + 1:]
        else:
            break  # only up to four white pixels are left
    return bits + '0' * (6 + len(pixels)) + '1' + tag


class TestCCITTUncompressedMode(unittest.TestCase):
    """ T.6 uncompressed mode: 1 is a black pixel, T = 1 is a black run next """

    def decode(self, bits, columns, rows, black_is_1=False):
        return ccittfaxdecode(pack_bits(bits), {
            'K': -1, 'Columns': columns, 'Rows': rows, 'BlackIs1': black_is_1})

    def test_the_encoder_follows_the_standard_table(self):
        # 01 + 1 + 00001, then the exit code without pixels and a white tag
        self.assertEqual(encode_uncompressed('01100001', '0'),
                         '0000001111' + '01' + '1' + '00001' + '00000010')
        # five white pixels are one code word, the others are exit pixels
        self.assertEqual(encode_uncompressed('0000000', '1'),
                         '0000001111' + '000001' + '00000000' + '1' + '1')

    def test_row_is_aligned_and_a_second_row_is_coded_after_it(self):
        # row 1 (1 black, 0 white): 0 1 1 0 0 0 0 1; row 2 repeats it, V0 four times
        # (changes at 1, 3, 7 and the end of the row)
        bits = encode_uncompressed('01100001', '0') + '1111'
        # white is 1: 1 0 0 1 1 1 1 0 = 0x9e in both rows, BlackIs1 gives 0x61
        self.assertEqual(self.decode(bits, 8, 2), b'\x9e\x9e')
        self.assertEqual(self.decode(bits, 8, 2, black_is_1=True), b'\x61\x61')
        self.assertEqual(self.decode(bits, 8, 0), b'\x9e\x9e')

    def test_the_run_goes_on_in_the_row_the_exit_code_tag_names(self):
        # row 1: B W W then black to the end: the uncompressed pixels 1 0 0 leave with
        # two white pixels in the exit code and a black tag, V0 (b1 is the row end)
        # fills the rest. Row 2 repeats it with four V0 codes.
        bits = '0000001111' + '1' + '00000000' + '1' + '1' + '1' + '1111'
        # white is 1: 0 1 1 0 0 0 0 0 = 0x60, BlackIs1: 1 0 0 1 1 1 1 1 = 0x9f
        self.assertEqual(self.decode(bits, 8, 2), b'\x60\x60')
        self.assertEqual(self.decode(bits, 8, 2, black_is_1=True), b'\x9f\x9f')

    def test_exit_to_horizontal_mode_with_a_white_run(self):
        # B B in uncompressed mode, exit with no pixels and a white tag, then
        # horizontal mode: white run 3 (1000), black run 5 (0011)
        bits = '0000001111' + '1' + '1' + '00000010' + '001' + '1000' + '0011'
        # B B W W W B B B B B; white is 1: 00111000 00(000000)
        self.assertEqual(self.decode(bits, 10, 1), b'\x38\x00')
        self.assertEqual(self.decode(bits, 10, 1, black_is_1=True), b'\xc7\xc0')

    def test_pixels_run_across_rows(self):
        # three rows of 6 pixels: 000000 101101 110001 as one run of pixels,
        # which starts with 5 white pixels in one code word
        stream = '000000' + '101101' + '110001'
        bits = encode_uncompressed(stream, '0')
        self.assertEqual(self.decode(bits, 6, 3), b'\xfc\x48\x38')
        self.assertEqual(self.decode(bits, 6, 3, black_is_1=True), b'\x00\xb4\xc4')
        # Rows is optional, the exit code is read when the third row is complete
        self.assertEqual(self.decode(bits, 6, 0), b'\xfc\x48\x38')

    def test_exit_code_with_four_white_pixels(self):
        # 4 columns: row 1 is BBBB, row 2 is four white pixels that only the exit
        # code 00000000001T (ten zeros, 1, T = 0) carries; the row start is white,
        # so the tag is white. Row 3 is coded by V0 against the white row 2.
        stream = '1111' + '0000'
        bits = encode_uncompressed(stream, '0')
        self.assertEqual(bits, '0000001111' + '1' * 4 + '0' * 10 + '1' + '0')
        self.assertEqual(self.decode(bits + '1', 4, 3), b'\x00\xf0\xf0')
        self.assertEqual(self.decode(bits + '1', 4, 3, black_is_1=True), b'\xf0\x00\x00')

    def test_invalid_exit_code_is_an_error(self):
        # eleven zeros are not a code word of uncompressed mode
        with self.assertRaises(CCITTG4Parser.InvalidData):
            self.decode('0000001111' + '0' * 11 + '1' * 8, 8, 1)
