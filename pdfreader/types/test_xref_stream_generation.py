import unittest

from .native import Stream
from .xref import MAX_GEN, XRef


def xref_stream(rows, widths=(1, 3, 3)):
    data = b"".join(
        b"".join(value.to_bytes(width, "big") for value, width in zip(row, widths))
        for row in rows
    )
    info = {"Length": len(data), "W": list(widths), "Size": len(rows)}
    return Stream(info, data)


class XRefStreamGenerationTest(unittest.TestCase):
    """Generation numbers above 65535 in cross-reference *stream* rows."""

    def test_in_use_generation_overflow_is_kept_with_warning(self):
        stream = xref_stream([(1, 100, MAX_GEN + 1)])

        with self.assertLogs("pdfreader.types.xref", level="WARNING") as logs:
            xref = XRef.from_stream(stream)

        self.assertEqual(xref.in_use[0].generation, MAX_GEN + 1)
        self.assertEqual(xref.in_use[0].offset, 100)
        self.assertEqual(
            [m for m in logs.output if "Incorrect generation 65536 for entry 0" in m],
            logs.output)

    def test_free_generation_overflow_is_kept_with_warning(self):
        stream = xref_stream([(0, 0, 70000)])

        with self.assertLogs("pdfreader.types.xref", level="WARNING") as logs:
            xref = XRef.from_stream(stream)

        self.assertEqual(xref.free[0].generation, 70000)
        self.assertIn("Incorrect generation 70000 for entry 0", logs.output[0])

    def test_maximum_valid_generation_does_not_warn(self):
        stream = xref_stream([(1, 100, MAX_GEN)])

        with self.assertRaises(AssertionError):  # assertLogs fails when silent
            with self.assertLogs("pdfreader.types.xref", level="WARNING"):
                xref = XRef.from_stream(stream)
        self.assertEqual(xref.in_use[0].generation, MAX_GEN)


if __name__ == "__main__":
    unittest.main()
