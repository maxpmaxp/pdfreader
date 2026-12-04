import warnings
from pathlib import Path

import unittest

PACKAGE_DIR = Path(__file__).resolve().parent
ROOT = PACKAGE_DIR.parent

# Source trees checked besides the package. They exist in a repository
# checkout or an sdist, but not in an installed package: absent ones are skipped.
OPTIONAL_SOURCES = ('benchmarks', 'scripts', 'setup.py', 'doc/conf.py')


def _python_sources(path):
    if path.is_file():
        return [path]
    return sorted(path.rglob('*.py'))


class SourceSyntaxTests(unittest.TestCase):
    def assert_compiles_cleanly(self, sources):
        for source in sources:
            with self.subTest(source=str(source)):
                with warnings.catch_warnings():
                    warnings.simplefilter('error', SyntaxWarning)
                    warnings.simplefilter('error', DeprecationWarning)
                    compile(source.read_bytes(), str(source), 'exec')

    def test_package_sources_have_no_invalid_escape_warnings(self):
        sources = _python_sources(PACKAGE_DIR)
        self.assertTrue(sources)
        self.assert_compiles_cleanly(sources)

    def test_repository_sources_have_no_invalid_escape_warnings(self):
        present = [ROOT / name for name in OPTIONAL_SOURCES
                   if (ROOT / name).exists()]
        if not present:
            self.skipTest('no repository sources next to the package')
        sources = [s for path in present for s in _python_sources(path)]
        self.assert_compiles_cleanly(sources)


if __name__ == '__main__':
    unittest.main()
