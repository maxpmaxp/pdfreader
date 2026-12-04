import os
import unittest
import doctest

from . import decoders


def doctest_suite():
    suite = unittest.TestSuite()
    for m in decoders:
        suite.addTests(doctest.DocTestSuite(m))
    return suite


def suite():
    here = os.path.dirname(os.path.abspath(__file__))
    top = os.path.dirname(os.path.dirname(here))
    suite = unittest.TestLoader().discover(
        here, 'test_*', top_level_dir=top)
    suite.addTests(doctest_suite())
    return suite


def load_tests(loader, tests, ignore):
    # The unit tests are collected by the package-level discovery already.
    tests.addTests(doctest_suite())
    return tests


if __name__ == '__main__':
    runner = unittest.TextTestRunner()
    runner.run(suite())
