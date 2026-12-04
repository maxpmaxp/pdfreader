import os
import subprocess
import sys
import tempfile
import unittest

from pdfreader import tests as test_runner

COUNT_TESTS = (
    'from pdfreader.tests import suite; '
    'print(suite().countTestCases())'
)


class TestDiscovery(unittest.TestCase):
    def test_empty_discovery_fails_loudly(self):
        with tempfile.TemporaryDirectory() as empty:
            with self.assertRaises(RuntimeError):
                test_runner.discover_tests(empty, empty)

    def test_suite_does_not_depend_on_current_directory(self):
        env = dict(os.environ)
        env['PYTHONPATH'] = os.pathsep.join(
            [test_runner.TOP_LEVEL_DIR] + env.get('PYTHONPATH', '').split(os.pathsep))
        with tempfile.TemporaryDirectory() as elsewhere:
            output = subprocess.check_output(
                [sys.executable, '-c', COUNT_TESTS], cwd=elsewhere, env=env)
        # Doctests alone are only a handful of cases; unit tests number in the hundreds.
        self.assertGreater(int(output.decode().strip().splitlines()[-1]), 200)


if __name__ == '__main__':
    unittest.main()
