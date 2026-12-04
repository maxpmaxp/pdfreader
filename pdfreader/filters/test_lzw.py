import logging
import unittest

from .lzw import (BitUnpacker, ByteDecoder, CLEAR_CODE, DEFAULT_MAX_BITS,
                  END_OF_INFO_CODE, Decoder, decode, decompress)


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


def lzw_encode(data, early_change=1, eoi=True):
    """Independent PDF LZW encoder written from ISO 32000-1, 7.4.4.

    The code width is the number of bits needed for the largest code that
    can be emitted next: with EarlyChange 1 the width grows one code
    earlier than strictly necessary, with 0 as late as possible.
    """
    table = dict((bytes([value]), value) for value in range(256))
    next_code = 258
    out = []

    def width():
        return min(12, max(9, (next_code - 1 + early_change).bit_length()))

    def emit(code):
        out.append(format(code, '0{}b'.format(width())))

    emit(CLEAR_CODE)
    current = b''
    for value in data:
        candidate = current + bytes([value])
        if candidate in table:
            current = candidate
            continue
        emit(table[current])
        table[candidate] = next_code
        next_code += 1
        current = bytes([value])
        if next_code >= 4094:
            emit(CLEAR_CODE)
            table = dict((bytes([v]), v) for v in range(256))
            next_code = 258
    if current:
        emit(table[current])
        next_code += 1
    if eoi:
        emit(END_OF_INFO_CODE)
    bits = ''.join(out)
    bits += '0' * ((-len(bits)) % 8)
    return bytes(int(bits[i:i + 8], 2) for i in range(0, len(bits), 8))


def pseudo_random_bytes(count, seed=12345):
    value = seed
    out = bytearray()
    for _ in range(count):
        value = (value * 1103515245 + 12345) & 0x7fffffff
        out.append((value >> 16) & 0xff)
    return bytes(out)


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


class QuietLogMixin(object):

    def quiet_log(self):
        logger = logging.getLogger('pdfreader.filters.lzw')
        level = logger.level
        logger.setLevel(logging.ERROR)
        self.addCleanup(logger.setLevel, level)


class TestLZWEarlyChange(QuietLogMixin, unittest.TestCase):

    # Streams that stay on both sides of the 9/10, 10/11 and 11/12 bit
    # width changes (codes 511/512, 1023/1024 and 2047/2048).
    DATA = pseudo_random_bytes(9000)

    def test_default_is_early_change(self):
        for size in (10, 600, 1500, 3000, 9000):
            data = self.DATA[:size]
            compressed = lzw_encode(data, early_change=1)
            self.assertEqual(decompress(compressed), data)
            self.assertEqual(decode(compressed, {}), data)
            self.assertEqual(decode(compressed, {'EarlyChange': 1}), data)

    def test_default_matches_independent_tiff_lzw_writer(self):
        try:
            import io
            from PIL import Image
        except ImportError:  # pragma: no cover
            self.skipTest('Pillow is not available')
        data = pseudo_random_bytes(100 * 100)
        out = io.BytesIO()
        Image.frombytes('L', (100, 100), data).save(
            out, 'TIFF', compression='tiff_lzw', tiffinfo={278: 100})
        raw = out.getvalue()
        tags = Image.open(io.BytesIO(raw)).tag_v2
        offsets, counts = tags[273], tags[279]
        if not isinstance(offsets, tuple):
            offsets, counts = (offsets,), (counts,)
        strips = b''.join(
            decompress(raw[offset:offset + count])
            for offset, count in zip(offsets, counts))
        self.assertEqual(strips, data)

    def test_early_change_zero(self):
        for size in (10, 600, 1500, 3000, 9000):
            data = self.DATA[:size]
            compressed = lzw_encode(data, early_change=0)
            self.assertEqual(decompress(compressed, 0), data)
            self.assertEqual(decode(compressed, {'EarlyChange': 0}), data)

    def test_width_changes_depend_on_early_change(self):
        self.quiet_log()
        # 253 distinct two-byte strings add the 511th and 512th entries
        # around the first width change, so the two modes diverge there.
        data = pseudo_random_bytes(1500)
        early = lzw_encode(data, early_change=1)
        late = lzw_encode(data, early_change=0)
        self.assertNotEqual(early, late)
        self.assertNotEqual(decode(early, {'EarlyChange': 0}), data)
        self.assertNotEqual(decode(late, {}), data)

    def test_predictor_is_applied_with_early_change_zero(self):
        rows = b'\x00\x01\x02\x03' + b'\x02\x01\x01\x01'
        compressed = lzw_encode(rows, early_change=0)
        self.assertEqual(
            decode(compressed, {'EarlyChange': 0, 'Predictor': 12,
                                'Columns': 3}),
            b'\x01\x02\x03\x02\x03\x04')

    def test_invalid_early_change_falls_back_to_default(self):
        data = self.DATA[:3000]
        compressed = lzw_encode(data, early_change=1)
        for value in (2, -1, 'x', 0.5):
            with self.subTest(value=value):
                with self.assertLogs('pdfreader.filters.lzw', 'WARNING'):
                    self.assertEqual(
                        decode(compressed, {'EarlyChange': value}), data)


class TestLZWDamagedStreams(QuietLogMixin, unittest.TestCase):

    def test_missing_end_of_information_is_accepted(self):
        data = pseudo_random_bytes(700)
        compressed = lzw_encode(data, eoi=False)
        self.assertEqual(decode(compressed, {}), data)

    def test_truncated_stream_returns_decoded_prefix(self):
        self.quiet_log()
        data = pseudo_random_bytes(3000)
        compressed = lzw_encode(data)
        decoded = decode(compressed[:len(compressed) // 2], {})
        self.assertTrue(0 < len(decoded) < len(data))
        self.assertEqual(decoded, data[:len(decoded)])

    def test_invalid_code_returns_data_before_the_error(self):
        compressed = pack_codes([CLEAR_CODE, 0x41, 0x42, 0x43, 400,
                                 0x44, END_OF_INFO_CODE])
        with self.assertRaises(ValueError):
            decompress(compressed)
        with self.assertLogs('pdfreader.filters.lzw', 'WARNING'):
            self.assertEqual(decode(compressed, {}), b'ABC')

    def test_invalid_first_code_yields_empty_data(self):
        compressed = pack_codes([CLEAR_CODE, 300, END_OF_INFO_CODE])
        with self.assertLogs('pdfreader.filters.lzw', 'WARNING'):
            self.assertEqual(decode(compressed, {}), b'')

    def test_data_after_end_of_information_is_ignored(self):
        compressed = lzw_encode(b'hello hello hello') + b'\xff' * 8
        self.assertEqual(decode(compressed, {}), b'hello hello hello')

    def test_damaged_predicted_stream_keeps_complete_rows(self):
        rows = b'\x00\x01\x02\x03' + b'\x00\x04\x05\x06'
        codes = ([CLEAR_CODE] + list(rows[:6]) + [400] + list(rows[6:]) +
                 [END_OF_INFO_CODE])
        with self.assertLogs('pdfreader.filters.lzw', 'WARNING'):
            self.assertEqual(
                decode(pack_codes(codes),
                       {'Predictor': 10, 'Columns': 3}),
                b'\x01\x02\x03')


if __name__ == '__main__':
    unittest.main()
