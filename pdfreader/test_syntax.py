import warnings
from pathlib import Path

import unittest


class SourceSyntaxTests(unittest.TestCase):
    def test_package_sources_have_no_invalid_escape_warnings(self):
        package_dir = Path(__file__).parent
        for source in package_dir.rglob('*.py'):
            with self.subTest(source=source):
                with warnings.catch_warnings():
                    warnings.simplefilter('error', SyntaxWarning)
                    warnings.simplefilter('error', DeprecationWarning)
                    compile(source.read_bytes(), str(source), 'exec')


if __name__ == '__main__':
    unittest.main()
