import doctest
import os
import unittest

import pdfreader.buffer, pdfreader.cache, pdfreader.document, pdfreader.safety, pdfreader.utils

PACKAGE_DIR = os.path.dirname(os.path.abspath(__file__))
TOP_LEVEL_DIR = os.path.dirname(PACKAGE_DIR)


def discover_tests(start_dir=PACKAGE_DIR, top_level_dir=TOP_LEVEL_DIR):
    """Discover unit tests relative to the package, not the current directory.

    Raises ``RuntimeError`` when nothing is found, so that a broken layout
    can never be reported as a successful (empty) run.
    """
    tests = unittest.TestLoader().discover(
        start_dir, pattern='test*.py', top_level_dir=top_level_dir)
    if tests.countTestCases() == 0:
        raise RuntimeError(
            'no tests discovered under {!r}'.format(start_dir))
    return tests


def suite():
    suite = discover_tests()
    suite.addTests(doctest.DocTestSuite(pdfreader.buffer))
    suite.addTests(doctest.DocTestSuite(pdfreader.cache))
    suite.addTests(doctest.DocTestSuite(pdfreader.document))
    suite.addTests(doctest.DocTestSuite(pdfreader.safety))
    suite.addTests(doctest.DocTestSuite(pdfreader.utils))
    return suite


if __name__ == '__main__':
    runner = unittest.TextTestRunner()
    result = runner.run(suite())
    raise SystemExit(not result.wasSuccessful())
