import unittest

from .lzw import (BitUnpacker, ByteDecoder, CLEAR_CODE, DEFAULT_MAX_BITS,
                  END_OF_INFO_CODE, Decoder, decompress)


def pack_codes(codepoints):
    """Pack independently supplied PDF LZW codes into an MSB-first stream."""
    code_size = END_OF_INFO_CODE + 1
    point_width = 9
    bits = []

    for codepoint in codepoints:
        bits.extend(
            int(bit) for bit in
            format(codepoint, '0{}b'.format(point_width)))

        if codepoint in (CLEAR_CODE, END_OF_INFO_CODE):
            code_size = END_OF_INFO_CODE + 1
            point_width = 9
        else:
            code_size += 1
            if (code_size >= (1 << point_width) and
                    point_width < DEFAULT_MAX_BITS):
                point_width += 1

    bits.extend([0] * ((-len(bits)) % 8))
    return bytes(
        sum(bit << (7 - index) for index, bit in enumerate(bits[offset:offset + 8]))
        for offset in range(0, len(bits), 8))


class TestLZWDecoder(unittest.TestCase):

    def test_byte_decoder_stops_before_end_of_information(self):
        compressed = pack_codes([
            CLEAR_CODE, 0x00, 0x7f, 0xff, END_OF_INFO_CODE,
        ])

        self.assertEqual(ByteDecoder().decodefrombytes(compressed),
                         b'\x00\x7f\xff')
        self.assertEqual(decompress(compressed + b'ignored after eoi'),
                         b'\x00\x7f\xff')

    def test_decoder_rejects_direct_end_of_information(self):
        with self.assertRaises(ValueError):
            Decoder().decode([END_OF_INFO_CODE])

    def test_kwkwk_code_uses_first_byte_of_previous_value(self):
        self.assertEqual(Decoder().decode([ord('A'), 258]), b'AAA')

    def test_invalid_unknown_code_does_not_mutate_decoder(self):
        decoder = Decoder()
        decoder.decode([ord('A')])
        codepoints = dict(decoder._codepoints)
        prefix = decoder._prefix

        with self.assertRaises(ValueError):
            decoder.decode([decoder.code_size() + 1])

        self.assertEqual(decoder._codepoints, codepoints)
        self.assertEqual(decoder._prefix, prefix)
        self.assertEqual(decoder.decode([decoder.code_size()]), b'AA')

        with self.assertRaises(ValueError):
            Decoder().decode([END_OF_INFO_CODE + 1])

    def test_decoder_dictionary_stops_at_twelve_bits(self):
        decoder = Decoder()
        max_code_size = 1 << DEFAULT_MAX_BITS
        codepoints = [0] * (max_code_size - decoder.code_size() + 9)

        self.assertEqual(decoder.decode(codepoints), b'\x00' * len(codepoints))
        self.assertEqual(decoder.code_size(), max_code_size)
        self.assertEqual(decoder._prefix, b'\x00')

        decoder.decode([CLEAR_CODE])
        self.assertEqual(decoder.code_size(), END_OF_INFO_CODE + 1)
        self.assertIsNone(decoder._prefix)

    def test_unpacker_keeps_twelve_bit_width_until_clear(self):
        codepoints = ([0] * ((1 << DEFAULT_MAX_BITS) -
                             (END_OF_INFO_CODE + 1)) +
                      [CLEAR_CODE, 0x41, END_OF_INFO_CODE])
        compressed = pack_codes(codepoints)

        self.assertEqual(
            list(BitUnpacker(END_OF_INFO_CODE + 1).unpack(compressed)),
            codepoints)


if __name__ == '__main__':
    unittest.main()
