import unittest
import zlib
from base64 import a85encode

from . import apply_filter, limits
from ..exceptions import FilterLimitError
from unittest import mock

PAYLOAD = bytes(range(256)) * 80


class DamagedFlateTest(unittest.TestCase):
    def setUp(self):
        self.encoded = zlib.compress(PAYLOAD)

    def decode(self, data, params=None):
        with self.assertLogs('pdfreader.filters.flate', 'WARNING'):
            return apply_filter('FlateDecode', data, params)

    def test_truncated_stream_returns_the_prefix(self):
        res = self.decode(self.encoded[:-8])

        self.assertGreater(len(res), 0)
        self.assertEqual(res, PAYLOAD[:len(res)])

    def test_missing_checksum_returns_everything(self):
        self.assertEqual(self.decode(self.encoded[:-4]), PAYLOAD)

    def test_wrong_checksum_returns_everything(self):
        self.assertEqual(self.decode(self.encoded[:-4] + b'\0\0\0\0'), PAYLOAD)

    def test_corrupt_data_returns_the_prefix_before_the_damage(self):
        text = b' '.join(('word%d' % (i * i % 997)).encode('ascii') for i in range(20000))
        damaged = bytearray(zlib.compress(text))
        damaged[len(damaged) * 9 // 10] ^= 0xFF
        res = self.decode(bytes(damaged))

        self.assertGreater(len(res), 50000)
        self.assertEqual(res[:50000], text[:50000])

    def test_garbage_gives_empty_data(self):
        self.assertEqual(self.decode(b'BROKEN_STREAM'), b'')

    def test_truncated_png_predicted_stream_keeps_complete_rows(self):
        rows = b''.join(b'\x00' + bytes([i]) * 10 for i in range(100))
        encoded = zlib.compress(rows)

        res = self.decode(encoded[:-12], {'Predictor': 10, 'Columns': 10})

        self.assertGreater(len(res), 0)
        self.assertEqual(len(res) % 10, 0)
        self.assertEqual(res, b''.join(bytes([i]) * 10 for i in range(len(res) // 10)))

    def test_limit_applies_to_damaged_streams(self):
        encoded = zlib.compress(bytes(100000))[:-4]

        with mock.patch.object(limits, 'MAX_DECODED_SIZE', 1000):
            with self.assertRaises(FilterLimitError):
                apply_filter('FlateDecode', encoded)

    def test_limit_applies_to_complete_streams(self):
        with mock.patch.object(limits, 'MAX_DECODED_SIZE', 1000):
            with self.assertRaises(FilterLimitError):
                apply_filter('FlateDecode', zlib.compress(bytes(100000)))

    def test_output_exactly_at_the_limit_is_allowed(self):
        with mock.patch.object(limits, 'MAX_DECODED_SIZE', 100000):
            self.assertEqual(apply_filter('FlateDecode', zlib.compress(bytes(100000))), bytes(100000))


class DamagedASCII85Test(unittest.TestCase):
    PLAIN = b'sample data for the ASCII85 filter'

    def decode(self, data):
        with self.assertLogs('pdfreader.filters.ascii85', 'WARNING'):
            return apply_filter('ASCII85Decode', data)

    def test_missing_end_marker(self):
        self.assertEqual(self.decode(a85encode(self.PLAIN)), self.PLAIN)

    def test_bytes_after_the_end_marker_are_ignored(self):
        self.assertEqual(self.decode(a85encode(self.PLAIN) + b'~>\nendstream garbage'), self.PLAIN)

    def test_whitespace_is_ignored(self):
        encoded = a85encode(self.PLAIN)
        self.assertEqual(apply_filter('A85', encoded[:7] + b'\r\n ' + encoded[7:] + b'~>'), self.PLAIN)

    def test_invalid_character_returns_the_groups_before_it(self):
        encoded = bytearray(a85encode(b'abcdefghijkl') + b'~>')
        encoded[7] = ord('{')

        self.assertEqual(self.decode(bytes(encoded)), b'abcd')

    def test_overflowing_group_returns_the_groups_before_it(self):
        self.assertEqual(self.decode(a85encode(b'abcd') + b'uuuuu~>'), b'abcd')

    def test_z_is_four_zero_bytes_in_the_prefix(self):
        self.assertEqual(self.decode(b'z' + a85encode(b'abcd') + b'{~>'), bytes(4) + b'abcd')

    def test_broken_stream(self):
        self.assertEqual(self.decode(b'{BROKEN_STREAM'), b'')


if __name__ == '__main__':
    unittest.main()
