import unittest
import zlib

from .flate import decode
from .predictors import _remove_predictors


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


if __name__ == '__main__':
    unittest.main()
