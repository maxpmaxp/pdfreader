"""The decoders that work on whole byte strings give the results of the plain byte-by-byte
definitions written down here."""
import logging
import random
import unittest
import zlib

from ..types.content import InlineImage
from ..types.native import Array, Name
from . import limits, lzw, predictors, runlength


def reference_lzw(data, early_change=1):
    """ Bit by bit LZW decoding. Returns (decoded bytes, error message or None) """
    bits = ''.join(format(byte, '08b') for byte in data)
    table = [bytes([i]) for i in range(256)] + [None, None]
    width, position, previous, out = 9, 0, None, []
    while position + width <= len(bits):
        code = int(bits[position:position + width], 2)
        position += width
        if code == 257:
            break
        if code == 256:
            table, previous, width = table[:258], None, 9
            continue
        if code < len(table):
            piece = table[code]
            if previous is not None and len(table) < 4096:
                table.append(previous + piece[:1])
        elif code == len(table) and previous is not None and len(table) < 4096:
            piece = previous + previous[:1]
            table.append(piece)
        else:
            return b''.join(out), "Invalid LZW codepoint: {}".format(code)
        out.append(piece)
        previous = piece
        if width < 12 and len(table) + 1 + early_change > (1 << width):
            width += 1
    return b''.join(out), None


def lzw_encode(data, early_change=1, clear_at_full=True):
    bits = []
    table, size, width = {bytes([i]): i for i in range(256)}, 258, 9

    def put(code):
        bits.append(format(code, '0{}b'.format(width)))

    put(256)
    current = b''
    for byte in data:
        extended = current + bytes([byte])
        if extended in table:
            current = extended
            continue
        put(table[current])
        if size < 4096:
            table[extended] = size
            size += 1
            if size + early_change > (1 << width) and width < 12:
                width += 1
        if clear_at_full and size >= 4094:
            put(256)
            table, size, width = {bytes([i]): i for i in range(256)}, 258, 9
        current = bytes([byte])
    if current:
        put(table[current])
        size += 1
        if size + early_change > (1 << width) and width < 12:
            width += 1
    put(257)
    text = ''.join(bits)
    text += '0' * (-len(text) % 8)
    return bytes(int(text[i:i + 8], 2) for i in range(0, len(text), 8))


def reference_run_length(data):
    out, index = bytearray(), 0
    while index < len(data):
        length = data[index]
        if length == 128:
            return bytes(out)
        if length > 128:
            if index + 1 >= len(data):
                break
            out += bytes([data[index + 1]] * (257 - length))
            index += 2
        else:
            chunk = data[index + 1:index + length + 2]
            if len(chunk) < length + 1:
                break
            out += chunk
            index += length + 2
    return b''


def reference_png(data, columns, colors, bpc):
    row_length = (columns * colors * bpc + 7) // 8
    bpp = max(1, (colors * bpc + 7) // 8)
    previous, out = bytearray(row_length), bytearray()
    for i in range(0, len(data), row_length + 1):
        kind, row = data[i], bytearray(data[i + 1:i + row_length + 1])
        if kind <= 4:
            for n in range(len(row)):
                left = row[n - bpp] if n >= bpp else 0
                above = previous[n]
                upper_left = previous[n - bpp] if n >= bpp else 0
                if kind == 0:
                    predicted = 0
                elif kind == 1:
                    predicted = left
                elif kind == 2:
                    predicted = above
                elif kind == 3:
                    predicted = (left + above) // 2
                else:
                    estimate = left + above - upper_left
                    distances = [(abs(estimate - v), k) for k, v in enumerate((left, above, upper_left))]
                    predicted = (left, above, upper_left)[min(distances)[1]]
                row[n] = (row[n] + predicted) & 255
        out += row
        previous = row
    return bytes(out)


def reference_tiff8(data, columns, colors):
    out = bytearray(data)
    row_length = columns * colors
    for start in range(0, len(out), row_length):
        for i in range(start + colors, start + row_length):
            out[i] = (out[i] + out[i - colors]) & 255
    return bytes(out)


class QuietLogMixin(object):

    def setUp(self):
        logging.disable(logging.CRITICAL)
        self.addCleanup(logging.disable, logging.NOTSET)


class TestLZWMatchesBitByBitDecoding(QuietLogMixin, unittest.TestCase):

    def test_round_trips_and_damaged_streams(self):
        rng = random.Random(7)
        for case in range(60):
            alphabet = rng.choice([2, 5, 256])
            data = bytes(rng.randrange(alphabet) for _ in range(rng.choice([0, 1, 700, 3000, 9000])))
            early = case % 2
            encoded = lzw_encode(data, early, clear_at_full=case % 3 != 0)
            self.assertEqual(lzw.decompress(encoded, early), data)
            self.assertEqual(reference_lzw(encoded, early), (data, None))
            damaged = bytearray(encoded)
            for _ in range(3):
                if damaged:
                    damaged[rng.randrange(len(damaged))] = rng.randrange(256)
            for stream in (bytes(damaged), encoded[:rng.randrange(len(encoded) + 1)],
                           bytes(rng.randrange(256) for _ in range(rng.randrange(40)))):
                expected, error = reference_lzw(stream, early)
                if error is None:
                    self.assertEqual(lzw.decompress(stream, early), expected)
                else:
                    with self.assertRaises(lzw.LZWDataError) as caught:
                        lzw.decompress(stream, early)
                    self.assertEqual(str(caught.exception), error)
                    self.assertEqual(caught.exception.partial, expected)
                    self.assertEqual(lzw.decode(stream, {'EarlyChange': early}), expected)

    def test_output_limit_is_enforced(self):
        data = b'abc' * 1000
        encoded = lzw_encode(data)
        self.addCleanup(setattr, limits, 'MAX_DECODED_SIZE', limits.MAX_DECODED_SIZE)
        limits.MAX_DECODED_SIZE = len(data)
        self.assertEqual(lzw.decompress(encoded), data)
        limits.MAX_DECODED_SIZE = len(data) - 1
        with self.assertRaises(limits.FilterLimitError):
            lzw.decompress(encoded)


class TestRunLengthMatchesStateMachine(QuietLogMixin, unittest.TestCase):

    def test_random_streams(self):
        rng = random.Random(3)
        for _ in range(500):
            stream = bytes(rng.choice([0, 1, 2, 5, 127, 128, 129, 200, 255, rng.randrange(256)])
                           for _ in range(rng.randrange(0, 40)))
            self.assertEqual(runlength.decode(stream), reference_run_length(stream), stream)

    def test_output_limit_is_enforced(self):
        self.addCleanup(setattr, limits, 'MAX_DECODED_SIZE', limits.MAX_DECODED_SIZE)
        limits.MAX_DECODED_SIZE = 9
        self.assertEqual(runlength.decode(bytes([253, 65, 128])), b'AAAA')
        with self.assertRaises(limits.FilterLimitError):
            runlength.decode(bytes([246, 65, 128]))


class TestPredictorsMatchByteByByteDefinitions(QuietLogMixin, unittest.TestCase):

    def test_png_rows(self):
        rng = random.Random(11)
        for _ in range(300):
            colors, bpc = rng.choice([(1, 8), (3, 8), (4, 8), (1, 1), (3, 4), (1, 16), (3, 16)])
            columns = rng.choice([1, 2, 7, 33])
            row_length = (columns * colors * bpc + 7) // 8
            data = bytearray()
            for _ in range(rng.randrange(1, 8)):
                data.append(rng.choice([0, 1, 2, 3, 4, 5]))
                data += bytes(rng.choice([0, 127, 128, 255, rng.randrange(256)]) for _ in range(row_length))
            self.assertEqual(
                predictors._remove_predictors(bytes(data), 15, columns, colors, bpc),
                reference_png(data, columns, colors, bpc))

    def test_tiff_8_bits(self):
        rng = random.Random(5)
        for _ in range(100):
            colors, columns = rng.choice([1, 3, 4]), rng.choice([1, 2, 9, 40])
            data = bytes(rng.randrange(256) for _ in range(colors * columns * rng.randrange(1, 6)))
            self.assertEqual(predictors._remove_predictors(data, 2, columns, colors, 8),
                             reference_tiff8(data, columns, colors))


class TestByteOrders(unittest.TestCase):
    """ The running sums read the low byte of native 8 byte integers: both byte orders are checked
        against the definition, whatever the byte order of the machine running the tests. """

    def test_lowest_bytes_in_both_byte_orders(self):
        rng = random.Random(7)
        values = [rng.randrange(1 << 64) for _ in range(50)] + [0, 255, 256, (1 << 64) - 1]
        expected = bytes(value & 255 for value in values)
        for order in ('little', 'big'):
            packed = b''.join(value.to_bytes(8, order) for value in values)
            self.assertEqual(predictors._lowest_bytes(packed, order), expected)

    def test_running_sum_matches_definition(self):
        rng = random.Random(8)
        data = bytes(rng.randrange(256) for _ in range(1000))
        total, expected = 0, bytearray()
        for byte in data:
            total = (total + byte) & 255
            expected.append(total)
        self.assertEqual(predictors._running_sum_modulo_256(data), bytes(expected))
        self.assertEqual(predictors._running_sum_modulo_256(b''), b'')


class TestInlineImageFilteredFollowsChanges(unittest.TestCase):

    def make(self, raw):
        return InlineImage({'W': 4, 'H': 4, 'CS': Name('G'), 'BPC': 8, 'F': Name('Fl')},
                           zlib.compress(raw))

    def test_changes_are_followed(self):
        image = self.make(bytes(range(16)))
        self.assertEqual(image.filtered, bytes(range(16)))
        image.data = zlib.compress(bytes(range(16, 32)))
        self.assertEqual(image.filtered, bytes(range(16, 32)))
        image.data = bytearray(zlib.compress(bytes(16)))
        self.assertEqual(image.filtered, bytes(16))
        image.data[:] = zlib.compress(bytes([9] * 16))
        self.assertEqual(image.filtered, bytes([9] * 16))
        image.dictionary['DP'] = {'Predictor': 12, 'Columns': 3}
        self.assertEqual(image.filtered, predictors._remove_predictors(
            bytes([9] * 16), 12, 3, 1, 8))
        image.dictionary['DP']['Predictor'] = 11
        self.assertEqual(image.filtered, predictors._remove_predictors(
            bytes([9] * 16), 11, 3, 1, 8))
        image.dictionary['F'] = Array([Name('AHx')])
        image.data = b'0102>'
        image.dictionary.pop('DP')
        self.assertEqual(image.filtered, b'\x01\x02')

    def test_unfiltered_data_is_returned_as_is(self):
        data = bytearray(b'abc')
        image = InlineImage({'W': 3, 'H': 1, 'CS': Name('G'), 'BPC': 8}, data)
        self.assertIs(image.filtered, data)
        data[0] = 0
        self.assertEqual(image.filtered, b'\x00bc')


class TestDecodedSamples(unittest.TestCase):

    def test_samples_of_every_size(self):
        data = bytes([0b10110010, 0b01111000, 0xff])
        for bpc in (None, 1, 2, 4, 8):
            image = InlineImage({'W': 3, 'H': 1, 'IM': True, 'BPC': bpc} if bpc else {'IM': True}, data)
            size = bpc or 1
            expected = [int(''.join(format(b, '08b') for b in data)[i:i + size], 2)
                        for i in range(0, 24, size)]
            self.assertEqual(image.decoded, expected)
        image = InlineImage({'BPC': 4, 'D': Array(range(100, 116))}, data)
        self.assertEqual(image.decoded[:4], [111, 102, 107, 108])
        image = InlineImage({'BPC': 12}, data)
        self.assertEqual(image.decoded, [0b101100100111, 0b100011111111])
        image = InlineImage({'BPC': 16}, data)
        self.assertEqual(image.decoded, [0b1011001001111000, 0xff])


if __name__ == '__main__':
    unittest.main()
