import time
import unittest

from .asciihex import decode


class ASCIIHexDecodeTest(unittest.TestCase):

    def test_whitespace_end_marker_and_odd_digit(self):
        self.assertEqual(decode(b"64 61\n74\r61 20>ignored"), b"data ")
        self.assertEqual(decode(b"7>"), b"p")
        self.assertEqual(decode(b""), b"")

    def test_broken_pair_keeps_the_preceding_bytes(self):
        with self.assertLogs("pdfreader.filters.asciihex", level="ERROR"):
            self.assertEqual(decode(b"4142ZZ4344>"), b"AB")

    def test_decoding_is_linear(self):
        data = b"41 " * 700000 + b">"
        started = time.perf_counter()
        self.assertEqual(decode(data), b"A" * 700000)
        self.assertLess(time.perf_counter() - started, 3)
        started = time.perf_counter()
        with self.assertLogs("pdfreader.filters.asciihex", level="ERROR"):
            self.assertEqual(len(decode(b"41" * 500000 + b"ZZ>")), 500000)
        self.assertLess(time.perf_counter() - started, 5)


if __name__ == "__main__":
    unittest.main()
