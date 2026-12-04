import mmap
import unittest
from io import BytesIO

from .buffer import Buffer, _BULK_READ_CHUNK


class ShortReadBytesIO(BytesIO):

    def __init__(self, data, read_size):
        super(ShortReadBytesIO, self).__init__(data)
        self.read_size = read_size
        self.max_requested_size = 0

    def read(self, size=-1):
        if size < 0:
            size = self.read_size
        self.max_requested_size = max(self.max_requested_size, size)
        return super(ShortReadBytesIO, self).read(min(size, self.read_size))


class BufferTest(unittest.TestCase):

    def test_read_crosses_block_boundaries(self):
        buffer = Buffer(b'0123456789', 0, 3)

        self.assertEqual(buffer.read(8), b'01234567')
        self.assertEqual(buffer.current, b'8')
        self.assertLessEqual(len(buffer.data), buffer.block_size)

    def test_current_reuses_immutable_one_byte_values(self):
        buffer = Buffer(b'00', 0, 2)

        first = buffer.current
        buffer.next()

        self.assertIs(first, buffer.current)

    def test_mapped_input_preserves_boundary_reads(self):
        mapped = mmap.mmap(-1, 10)
        try:
            mapped.write(b'0123456789')
            mapped.seek(0)
            buffer = Buffer(mapped, 0, 3)

            self.assertEqual(buffer.read(8), b'01234567')
            self.assertEqual(buffer.current, b'8')
        finally:
            mapped.close()

    def test_read_tolerates_short_file_reads(self):
        buffer = Buffer(ShortReadBytesIO(b'0123456789', 1), 0, 4)

        self.assertEqual(buffer.read(10), b'0123456789')
        self.assertIsNone(buffer.current)

    def test_read_backward_crosses_block_boundaries(self):
        buffer = Buffer(b'0123456789', -1, 3)

        self.assertEqual(buffer.read_backward(8), b'23456789')
        self.assertEqual(buffer.current, b'1')
        self.assertLessEqual(len(buffer.data), buffer.block_size)

    def test_forward_and_backward_reads_share_boundary_byte(self):
        buffer = Buffer(b'0123456789', 0, 3)

        self.assertEqual(buffer.read(4), b'0123')
        self.assertEqual(buffer.read_backward(4), b'1234')
        self.assertEqual(buffer.current, b'0')

    def test_read_forward_after_prev_crosses_a_block_boundary(self):
        buffer = Buffer(b'012345', 0, 3)
        self.assertEqual(buffer.read(3), b'012')
        self.assertEqual(buffer.prev(), b'3')

        self.assertEqual(buffer.read(2), b'23')

    def test_read_backward_from_the_end_of_a_block(self):
        buffer = Buffer(b'012345', 0, 3)
        self.assertEqual(buffer.read(3), b'012')

        self.assertEqual(buffer.read_backward(2), b'23')
        self.assertEqual(buffer.current, b'1')

    def test_state_restores_across_window_changes(self):
        buffer = Buffer(b'0123456789', 0, 3)
        self.assertEqual(buffer.read(2), b'01')
        state = buffer.get_state()

        self.assertEqual(buffer.read(6), b'234567')
        buffer.set_state(state)

        self.assertEqual(buffer.current, b'2')
        self.assertEqual(buffer.read(6), b'234567')

    def test_reset_to_tail_keeps_window_bounded(self):
        buffer = Buffer(b'0123456789', -8, 3)

        self.assertEqual(buffer.current, b'9')
        self.assertEqual(buffer.data, b'789')
        self.assertEqual(buffer.read_backward(8), b'23456789')

    def test_reset_to_tail_clamps_to_a_short_input(self):
        for size in (0, 1, 5, 1023, 1024, 1025, 3000):
            for offset in (-1, -1024, -5000):
                with self.subTest(size=size, offset=offset):
                    data = bytes(bytearray(i % 251 for i in range(size)))
                    buffer = Buffer(BytesIO(data), offset, 1024)
                    want = data[max(0, size + offset):][-1024:]
                    self.assertEqual(buffer.data, want)
                    self.assertEqual(buffer.position, len(want) - 1 + max(0, size - len(want)))

    def test_reset_to_tail_of_a_short_file_on_disk(self):
        import os
        import tempfile
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "short.bin")
            with open(path, "wb") as target:
                target.write(b"%PDF-short\n%%EOF\n")
            with open(path, "rb") as source:
                buffer = Buffer(source, -1024, 1024)
                self.assertEqual(buffer.rfind(b"%%EOF", max_bytes=1024), 5)
                self.assertEqual(buffer.data, b"%PDF-short\n%%EOF\n")

    def test_large_sequential_reads_keep_the_window_bounded(self):
        stream = ShortReadBytesIO(b'x' * (1024 * 1024), 4096)
        buffer = Buffer(stream, 0, 1024)

        for _ in range(16):
            self.assertEqual(len(buffer.read(64 * 1024)), 64 * 1024)

        self.assertLessEqual(len(buffer.data), buffer.block_size)
        self.assertLessEqual(stream.max_requested_size, _BULK_READ_CHUNK)

    def test_bulk_read_matches_block_reads_and_keeps_navigation(self):
        payload = bytes(bytearray(range(256))) * 4096
        for n in (1025, 5000, _BULK_READ_CHUNK + 7,
                  3 * _BULK_READ_CHUNK + 1, len(payload) - 2000):
            for start in (0, 1, 1023, 1024, 777):
                buffer = Buffer(BytesIO(payload), start, 1024)
                self.assertEqual(payload[start:start + n], buffer.read(n))
                end = start + n
                self.assertEqual(end, buffer.position)
                self.assertEqual(payload[end:end + 1], buffer.current)
                self.assertEqual(payload[end:end + 1], buffer.next())
                self.assertEqual(payload[end + 1:end + 2], buffer.current)
                buffer.prev()
                buffer.prev()
                self.assertEqual(payload[end - 1:end], buffer.current)
                self.assertEqual(
                    payload[end - 5:end], buffer.read_backward(5))

    def test_bulk_read_past_eof_preserves_error_and_position(self):
        payload = b'x' * 5000
        buffer = Buffer(BytesIO(payload), 0, 1024)
        with self.assertRaises(TypeError):
            buffer.read(20000)
        self.assertIsNone(buffer.current)
        short = ShortReadBytesIO(payload, 100)
        buffer = Buffer(short, 0, 1024)
        self.assertEqual(payload, buffer.read(5000))
        self.assertLessEqual(short.max_requested_size, _BULK_READ_CHUNK)

    def test_find_handles_a_token_across_block_boundaries(self):
        buffer = Buffer(b'abc--token--tail', 0, 4)

        self.assertEqual(buffer.find(b'--token'), 3)
        self.assertEqual(buffer.current, b'a')
        self.assertLessEqual(len(buffer.data), buffer.block_size)

    def test_skip_until_moves_after_the_token(self):
        buffer = Buffer(b'abc--token--tail', 0, 4)

        self.assertTrue(buffer.skip_until(b'--token'))
        self.assertEqual(buffer.current, b'-')

    def test_skip_until_normalizes_a_position_before_the_start(self):
        buffer = Buffer(b'endobj42', 0, 3)
        buffer.prev()

        self.assertTrue(buffer.skip_until(b'endobj'))
        self.assertEqual(buffer.current, b'4')

    def test_failed_find_does_not_move_the_buffer(self):
        buffer = Buffer(b'0123456789', 0, 3)
        self.assertEqual(buffer.read(2), b'01')
        state = buffer.get_state()

        self.assertEqual(buffer.find(b'missing'), -1)
        self.assertEqual(buffer.get_state(), state)
        self.assertFalse(buffer.skip_until(b'missing'))
        self.assertEqual(buffer.get_state(), state)

    def test_find_rejects_an_empty_token(self):
        buffer = Buffer(b'012', 0, 2)

        with self.assertRaises(ValueError):
            buffer.find(b'')

    def test_find_honors_a_bounded_search(self):
        buffer = Buffer(b'012345token', 0, 3)

        self.assertEqual(-1, buffer.find(b'token', max_bytes=10))
        self.assertEqual(6, buffer.find(b'token', max_bytes=11))

    def test_rfind_handles_a_token_across_block_boundaries(self):
        buffer = Buffer(b'head--token--middle--token--tail', -1, 4)
        state = buffer.get_state()

        self.assertEqual(12, buffer.rfind(b'--token'))
        self.assertEqual(state, buffer.get_state())

    def test_rfind_honors_a_bounded_search(self):
        buffer = Buffer(b'head--token--tail', -1, 3)

        self.assertEqual(-1, buffer.rfind(b'--token', max_bytes=10))
        self.assertEqual(12, buffer.rfind(b'--token', max_bytes=16))

    def test_rfind_rejects_invalid_search_arguments(self):
        buffer = Buffer(b'payload', -1, 3)

        with self.assertRaises(ValueError):
            buffer.rfind(b'')
        with self.assertRaises(ValueError):
            buffer.rfind(b'x', max_bytes=-1)

    def test_skip_backwards_until_moves_to_the_token(self):
        buffer = Buffer(b'head--token--tail', -1, 3)

        self.assertTrue(buffer.skip_backwards_until(b'--token'))
        self.assertEqual(b'--token', buffer.read(7))

    def test_read_until_crosses_block_boundaries(self):
        buffer = Buffer(b'payload--token--tail', 0, 4)

        self.assertEqual(b'payload', buffer.read_until(b'--token'))
        self.assertEqual(buffer.current, b'-')

    def test_failed_read_until_does_not_move_the_buffer(self):
        buffer = Buffer(b'payload', 0, 3)
        state = buffer.get_state()

        self.assertIsNone(buffer.read_until(b'missing'))
        self.assertEqual(state, buffer.get_state())

    def test_read_past_eof_preserves_exception_type(self):
        buffer = Buffer(b'012', 0, 2)

        with self.assertRaises(TypeError):
            buffer.read(4)
        self.assertIsNone(buffer.prev())
        self.assertIsNone(buffer.prev())
        self.assertEqual(buffer.prev(), b'2')

    def test_read_before_start_preserves_exception_type(self):
        buffer = Buffer(b'012', 0, 2)

        with self.assertRaises(TypeError):
            buffer.read_backward(10)
        self.assertEqual(buffer.position, -2)
        self.assertIsNone(buffer.next())

    def test_remaining_bytes(self):
        buffer = Buffer(b'0123456789', 4, 3)

        self.assertEqual(buffer.remaining_bytes(), 6)
        buffer.read(6)
        self.assertEqual(buffer.remaining_bytes(), 0)
        self.assertEqual(buffer.read(0), b'')

    def assertSameLocation(self, expected, actual):
        self.assertEqual(expected.position, actual.position)
        self.assertEqual(expected.current, actual.current)
        for _ in range(4):
            self.assertEqual(expected.prev(), actual.prev())

    def test_forward_read_error_matches_stepping_one_byte_at_a_time(self):
        for data, start, block, count in (
                (b'012', 0, 2, 4), (b'012', 1, 2, 50), (b'0123456789', 3, 4, 40),
                (b'0123456789', 0, 3, 11), (b'', 0, 2, 5)):
            actual = Buffer(data, start, block)
            expected = Buffer(data, start, block)
            with self.assertRaises(TypeError):
                actual.read(count)
            available = max(0, len(data) - start)
            expected.read(available)
            for _ in range(count - available):
                expected.next()
            self.assertSameLocation(expected, actual)

    def test_read_before_start_error_matches_stepping_one_byte_at_a_time(self):
        for count in (1, 3, 7):
            actual = Buffer(b'0123', 0, 2)
            expected = Buffer(b'0123', 0, 2)
            actual.prev()
            expected.prev()
            with self.assertRaises(TypeError):
                actual.read(count)
            for _ in range(count):
                expected.next()
            self.assertSameLocation(expected, actual)

    def test_forward_read_error_with_a_huge_count_is_constant_time(self):
        buffer = Buffer(b'0123', 0, 2)

        with self.assertRaises(TypeError):
            buffer.read(10 ** 15)

        self.assertEqual(buffer.position, 10 ** 15)
        self.assertIsNone(buffer.current)


if __name__ == '__main__':
    unittest.main()
