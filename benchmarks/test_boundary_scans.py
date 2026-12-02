from contextlib import redirect_stderr
from io import StringIO
import unittest

from benchmarks.boundary_scans import CASES, _parse_args, run


class BoundaryScanBenchmarkTest(unittest.TestCase):

    def test_cases_preserve_deterministic_semantics(self):
        first = run(sorted(CASES), size=257, repeat=1)
        second = run(sorted(CASES), size=257, repeat=1)

        self.assertEqual(
            dict((name, case['facts']) for name, case in first['cases'].items()),
            dict((name, case['facts']) for name, case in second['cases'].items()),
        )

    def test_malformed_stream_reports_fallback_use(self):
        result = run(['malformed_stream'], size=257, repeat=1)

        self.assertEqual(
            {'endstream_fallbacks': 1},
            result['cases']['malformed_stream']['scan_statistics'],
        )

    def test_rejects_non_positive_repeat(self):
        with redirect_stderr(StringIO()):
            with self.assertRaises(SystemExit):
                _parse_args(['--repeat', '0'])


if __name__ == '__main__':
    unittest.main()
