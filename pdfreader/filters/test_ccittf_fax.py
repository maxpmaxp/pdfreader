import unittest

from .ccittfax import CCITTG3Parser, CCITTG4Parser, ccittfaxdecode


EOL = '000000000001'
WHITE = {
    0: '00110101',
    5: '1100',
    8: '10011',
    1728: '010011011',
    1792: '00000001000',
}
BLACK = {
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

    def test_mixed_group3_remains_unsupported(self):
        data = b'not decoded'

        self.assertIs(ccittfaxdecode(data, {'K': 1}), data)
