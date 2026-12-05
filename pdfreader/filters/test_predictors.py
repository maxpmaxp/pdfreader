import unittest
import zlib

from itertools import accumulate

from . import apply_filter
from .flate import decode
from .lzw import decode as lzw_decode
from .predictors import _remove_predictors
from ..exceptions import FilterException, FilterLimitError, UnsupportedFilterError


class PNGPredictorTest(unittest.TestCase):
    def test_row_filter_overrides_mismatched_fixed_predictor(self):
        encoded = zlib.compress(b'\x00\x2a')

        self.assertEqual(
            decode(encoded, {'Predictor': 12, 'Columns': 1}),
            b'\x2a',
        )

    def test_reconstructs_all_png_filter_types(self):
        encoded = (
            b'\x00\x0a\x14\x1e'
            b'\x01\x0a\x0a\x0a'
            b'\x02\x01\x02\x03'
            b'\x03\x0b\x0c\x0d'
            b'\x04\x01\x01\x01'
        )

        self.assertEqual(
            _remove_predictors(encoded, predictor=15, columns=3),
            b'\x0a\x14\x1e'
            b'\x0a\x14\x1e'
            b'\x0b\x16\x21'
            b'\x10\x1f\x2d'
            b'\x11\x20\x2e',
        )

    def test_uses_colors_and_component_width_for_row_size(self):
        encoded = b'\x00\x01\x02\x03\x04\x02\x01\x01\x01\x01'

        self.assertEqual(
            _remove_predictors(
                encoded,
                predictor=12,
                columns=2,
                colors=2,
                bits_per_component=8,
            ),
            b'\x01\x02\x03\x04\x02\x03\x04\x05',
        )

    def test_defaults_columns_to_one(self):
        encoded = zlib.compress(b'\x00\x2a')

        self.assertEqual(decode(encoded, {'Predictor': 12}), b'\x2a')

    def test_rejects_impossible_row_geometry_before_allocating(self):
        encoded = zlib.compress(b'\x00\x01')

        self.assertEqual(
            decode(encoded, {'Predictor': 12, 'Columns': 2 ** 31}),
            b'',
        )


class TIFFPredictorTest(unittest.TestCase):
    """ TIFF predictor 2: every sample is the difference to the same component of the previous pixel """

    def remove(self, data, **params):
        return _remove_predictors(data, 2, params.get('columns'), params.get('colors', 1),
                                  params.get('bits', 8))

    def test_issue_example_through_flate(self):
        encoded = zlib.compress(bytes([10, 20, 30, 30, 30, 30]))

        self.assertEqual(
            apply_filter('FlateDecode', encoded, {'Predictor': 2, 'Columns': 2, 'Colors': 3}),
            bytes.fromhex('0a141e28323c'),
        )

    def test_one_color_rows_are_independent(self):
        self.assertEqual(
            self.remove(bytes([1, 2, 3, 4, 5, 5, 5, 5]), columns=4),
            bytes([1, 3, 6, 10, 5, 10, 15, 20]),
        )

    def test_four_colors(self):
        self.assertEqual(
            self.remove(bytes([1, 2, 3, 4, 16, 32, 48, 64]), columns=2, colors=4),
            bytes([1, 2, 3, 4, 17, 34, 51, 68]),
        )

    def test_eight_bit_values_wrap_around(self):
        self.assertEqual(self.remove(bytes([250, 10]), columns=2), bytes([250, 4]))

    def test_sixteen_bit(self):
        self.assertEqual(
            self.remove(bytes.fromhex('0001 00ff 0001'), columns=3, bits=16),
            bytes.fromhex('0001 0100 0101'),
        )
        self.assertEqual(self.remove(bytes.fromhex('ffff 0001'), columns=2, bits=16),
                         bytes.fromhex('ffff 0000'))

    def test_sixteen_bit_two_colors(self):
        self.assertEqual(
            self.remove(bytes.fromhex('0001 0002 0003 0004'), columns=2, colors=2, bits=16),
            bytes.fromhex('0001 0002 0004 0006'),
        )

    def test_one_bit(self):
        self.assertEqual(self.remove(bytes([0b10101010]), columns=8, bits=1), bytes([0b11001100]))
        self.assertEqual(self.remove(bytes([0b11000000]), columns=8, bits=1), bytes([0b10000000]))

    def test_one_bit_row_padding(self):
        # 10 columns take two bytes per row, the six padding bits are ignored and stay zero
        self.assertEqual(
            self.remove(bytes([0b11111111, 0b11000000]), columns=10, bits=1),
            bytes([0b10101010, 0b10000000]),
        )

    def test_two_bit(self):
        self.assertEqual(self.remove(bytes([0b01101111]), columns=4, bits=2), bytes([0b01111001]))

    def test_four_bit_three_colors(self):
        self.assertEqual(self.remove(bytes([0x12, 0x3F, 0xFF]), columns=2, colors=3, bits=4),
                         bytes([0x12, 0x30, 0x12]))

    def test_lzw(self):
        encoded = b'9\x98M\xa7\x03a\x94@t2\x9e\x0e\x90\x00'

        self.assertEqual(
            lzw_decode(encoded, {'Predictor': 2, 'Columns': 11}),
            bytes(accumulate(b'sample text', lambda a, b: (a + b) & 255)),
        )

    def test_unsupported_bits_per_component_raises(self):
        encoded = zlib.compress(bytes(3))

        with self.assertRaises(UnsupportedFilterError):
            apply_filter('FlateDecode', encoded, {'Predictor': 2, 'Columns': 1, 'BitsPerComponent': 3})
        with self.assertRaises(FilterException):
            lzw_decode(b'9\x98M\xa7\x03a\x94@t2\x9e\x0e\x90\x00',
                       {'Predictor': 2, 'Columns': 1, 'BitsPerComponent': 3})

    def test_incomplete_last_row_is_dropped(self):
        self.assertEqual(self.remove(bytes([1, 1, 5]), columns=2), bytes([1, 2]))

    def test_huge_sub_byte_row_is_rejected_instead_of_unpacked(self):
        columns = 1 << 23
        with self.assertRaises(FilterLimitError):
            self.remove(bytes(columns // 8), columns=columns, bits=1)


class IncompleteRowTest(unittest.TestCase):
    def test_no_complete_row_allocates_nothing(self):
        import tracemalloc
        tracemalloc.start()
        try:
            res = _remove_predictors(b'\x00', predictor=12, columns=2 ** 40)
            peak = tracemalloc.get_traced_memory()[1]
        finally:
            tracemalloc.stop()
        self.assertEqual(res, b'')
        self.assertLess(peak, 1024 * 1024)

    def test_png_incomplete_last_row_is_dropped(self):
        encoded = zlib.compress(b'\x00\x01\x02\x00\x03')

        self.assertEqual(decode(encoded, {'Predictor': 12, 'Columns': 2}), b'\x01\x02')

    def test_lzw_png_incomplete_last_row_is_dropped(self):
        # 'sample text' is 11 bytes: rows of 6 bytes, the last 5 bytes are incomplete
        encoded = b'9\x98M\xa7\x03a\x94@t2\x9e\x0e\x90\x00'

        self.assertEqual(len(lzw_decode(encoded, {'Predictor': 10, 'Columns': 5})), 5)


if __name__ == '__main__':
    unittest.main()
