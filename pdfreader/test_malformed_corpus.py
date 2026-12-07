"""Every case of the synthetic malformed-PDF generator ends in a result or a PDFException."""
import io
import logging
import time
import unittest

from . import PDFDocument, SafetyLimits, SimplePDFViewer
from . import _malformed
from .exceptions import PDFException

TIGHT = SafetyLimits(
    max_objects=200, max_xref_sections=50, max_nesting_depth=20, recovery_work_factor=1)
MAX_SECONDS = 10


def walk(data, limits):
    """Open, list the pages, read their resources and render them all; return the page count."""
    document = PDFDocument(io.BytesIO(data), limits=limits)
    count = 0
    try:
        for page in document.pages():
            page.Resources
            count += 1
    finally:
        document.close()
    with SimplePDFViewer(io.BytesIO(data), limits=limits) as viewer:
        for _ in viewer.iter_pages():
            viewer.render()
    return count


class GeneratorTests(unittest.TestCase):

    def test_cases_are_deterministic_and_named_uniquely(self):
        first, second = _malformed.cases(), _malformed.cases()
        self.assertEqual(first, second)
        names = [name for name, _ in first]
        self.assertEqual(len(names), len(set(names)))
        self.assertGreaterEqual(len(names), 20)

    def test_valid_case_has_one_readable_page(self):
        document = PDFDocument(io.BytesIO(_malformed.build_pdf()))
        self.assertEqual(1, len(list(document.pages())))
        self.assertFalse(document.recovery)

    def test_sizes_stay_small_enough_for_every_test_run(self):
        for name, data in _malformed.cases():
            self.assertLess(len(data), 64 * 1024, name)


class CorpusTests(unittest.TestCase):

    def check(self, limits):
        logging.disable(logging.CRITICAL)
        self.addCleanup(logging.disable, logging.NOTSET)
        for name, data in _malformed.cases():
            with self.subTest(case=name):
                started = time.time()
                try:
                    walk(data, limits)
                except PDFException:
                    pass
                self.assertLess(time.time() - started, MAX_SECONDS)

    def test_default_limits(self):
        self.check(SafetyLimits())

    def test_tight_limits(self):
        self.check(TIGHT)

    def test_unlimited_where_allowed(self):
        self.check(SafetyLimits(max_objects=None, max_xref_sections=None))

    def test_valid_cases_open_under_tight_limits(self):
        for name, data in _malformed.cases():
            if name.startswith("valid"):
                with self.subTest(case=name):
                    self.assertEqual(1, walk(data, TIGHT))


def mutate(data, rnd):
    """A few byte-level edits chosen by ``rnd`` (a seeded ``random.Random``)."""
    data = bytearray(data)
    for _ in range(rnd.randint(1, 6)):
        if not data:
            break
        position = rnd.randrange(len(data))
        operation = rnd.randint(0, 3)
        if operation == 0:
            data[position] = rnd.randrange(256)
        elif operation == 1:
            del data[position:position + rnd.randint(1, 40)]
        elif operation == 2:
            data[position:position] = bytes(rnd.randrange(256) for _ in range(rnd.randint(1, 10)))
        else:
            start = rnd.randrange(len(data))
            data[position:position] = data[start:start + rnd.randint(1, 60)]
    return bytes(data)


class MutationTests(unittest.TestCase):
    """Seeded mutations of the corpus: only PDFException may escape (a strict contract)."""

    ROUNDS = 400

    def test_mutated_cases_end_in_a_result_or_a_pdf_exception(self):
        import random
        logging.disable(logging.CRITICAL)
        self.addCleanup(logging.disable, logging.NOTSET)
        rnd = random.Random(189)
        seeds = [data for _, data in _malformed.cases() if len(data) < 20000]
        for round_number in range(self.ROUNDS):
            data = mutate(rnd.choice(seeds), rnd)
            limits = rnd.choice((SafetyLimits(), TIGHT))
            try:
                walk(data, limits)
            except PDFException:
                pass
            except Exception as error:  # pragma: no cover - a bug in the library
                self.fail("round {} escaped with {!r}; input {!r}".format(
                    round_number, error, data[:200]))


if __name__ == "__main__":
    unittest.main()
