"""Malformed-input contract: damaged PDFs must raise a PDFException.

The corpus is deterministic: the generated sample PDFs are truncated at fixed
fractions of their length and have bytes flipped with fixed random seeds.
"""

import logging
import os
import random
import unittest
from io import BytesIO

from . import PDFDocument, PDFException, SimplePDFViewer


SAMPLES_DIR = os.path.join(
    os.path.dirname(os.path.dirname(__file__)), "doc", "examples", "pdfs",
)

# Built-in exceptions that may escape from low-level code on damaged inputs.
# None is tolerated for the sample mutations below (the fuzz harness under
# fuzz/ still explores far more inputs and keeps its own tolerated set); add a
# type here only as a tracked, temporary gap. Set PDFREADER_STRICT_CONTRACT=1
# to require a PDFException for every failure regardless of this list.
KNOWN_ESCAPES = ()
STRICT = os.environ.get("PDFREADER_STRICT_CONTRACT") == "1"

MAX_PAGES = 3
SEEDS = range(12)


def mutations(data):
    size = len(data)
    for step in range(1, 12):
        yield "truncate-{}".format(step), data[: size * step // 12]
    yield "empty", b""
    yield "garbage", bytes(
        random.Random(1).randrange(256) for _ in range(300)
    )
    for seed in SEEDS:
        rng = random.Random(seed)
        mutated = bytearray(data)
        for _ in range(1 + seed % 6):
            mutated[rng.randrange(size)] = rng.randrange(256)
        yield "flip-{}".format(seed), bytes(mutated)


def exercise(data):
    document = PDFDocument(BytesIO(data))
    for index, _ in enumerate(document.pages()):
        if index >= MAX_PAGES:
            break
    viewer = SimplePDFViewer(BytesIO(data))
    for index, _ in enumerate(viewer.iter_pages()):
        if index >= MAX_PAGES:
            break
        viewer.render()


class MutationContractTests(unittest.TestCase):

    def setUp(self):
        logging.disable(logging.CRITICAL)
        self.addCleanup(logging.disable, logging.NOTSET)

    def test_damaged_pdfs_raise_only_pdf_exceptions(self):
        samples = sorted(
            name for name in os.listdir(SAMPLES_DIR) if name.endswith(".pdf")
        )
        self.assertTrue(samples)
        tolerated = []
        failures = []
        for name in samples:
            with open(os.path.join(SAMPLES_DIR, name), "rb") as source:
                data = source.read()
            for label, mutated in mutations(data):
                try:
                    exercise(mutated)
                except PDFException:
                    pass
                except KNOWN_ESCAPES as error:
                    tolerated.append((name, label, type(error).__name__))
                except Exception as error:
                    failures.append((name, label, repr(error)[:100]))
        self.assertEqual([], failures)
        if STRICT:
            self.assertEqual([], tolerated)

    def test_corpus_is_deterministic(self):
        data = b"%PDF-1.4\n" + bytes(range(256))
        self.assertEqual(list(mutations(data)), list(mutations(data)))


if __name__ == "__main__":
    unittest.main()
