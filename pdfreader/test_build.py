"""PDFDocument.build(lazy=False): loop protection and no mutation of cached objects."""
import io
import unittest

from . import PDFDocument
from .types import IndirectReference, Page, Stream
from .test_cycles import time_limit
from .viewer.test_glyph_diagnostics import _pdf, _stream

CATALOG = b"<< /Type /Catalog /Pages 2 0 R >>"
PAGES = b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>"
PAGE = b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 10 10] >>"


def open_objects(extra):
    objects = {1: CATALOG, 2: PAGES, 3: PAGE}
    objects.update(extra)
    return PDFDocument(io.BytesIO(_pdf(objects)))


class EagerBuildTest(unittest.TestCase):

    def test_page_with_parent_and_kids_cycle(self):
        doc = open_objects({})
        built = doc.build(IndirectReference(3, 0), lazy=False)
        self.assertIsInstance(built, Page)
        self.assertEqual(built["MediaBox"], [0, 0, 10, 10])
        self.assertEqual(built["Parent"]["Type"], "Pages")

    def test_self_referencing_array_object(self):
        doc = open_objects({4: b"[4 0 R 5]"})
        built = doc.build(IndirectReference(4, 0), lazy=False)
        self.assertEqual(len(built), 2)
        self.assertEqual(built[1], 5)

    def test_self_referencing_dictionary_object(self):
        doc = open_objects({4: b"<< /Self 4 0 R /Other [4 0 R] /N 1 >>"})
        built = doc.build(IndirectReference(4, 0), lazy=False)
        self.assertEqual(built["N"], 1)

    def test_self_referencing_stream_object(self):
        doc = open_objects({4: _stream(b"abc", prefix=b"/Me 4 0 R /Page 3 0 R ")})
        built = doc.build(IndirectReference(4, 0), lazy=False)
        self.assertIsInstance(built, Stream)
        self.assertEqual(built.stream, b"abc")

    def test_cached_object_is_not_mutated(self):
        doc = open_objects({4: _stream(b"abc", prefix=b"/Other 3 0 R ")})
        cached = doc.build(IndirectReference(4, 0))
        before = dict(cached.dictionary)
        built = doc.build(IndirectReference(4, 0), lazy=False)
        self.assertIsNot(built, cached)
        self.assertEqual(cached.dictionary, before)
        self.assertIsInstance(before["Other"], IndirectReference)
        self.assertIs(doc.build(IndirectReference(4, 0)), cached)
        self.assertIsInstance(built.dictionary["Other"], Page)

    def test_shared_references_are_not_expanded_exponentially(self):
        objects = {}
        depth = 40
        for n in range(4, 4 + depth):
            objects[n] = b"[%d 0 R %d 0 R]" % (n + 1, n + 1)
        objects[4 + depth] = b"(leaf)"
        doc = open_objects(objects)
        with time_limit(5):
            built = doc.build(IndirectReference(4, 0), lazy=False)
        self.assertEqual(len(built), 2)

    def test_very_long_reference_chain_does_not_overflow_the_stack(self):
        objects = {}
        depth = 3000
        for n in range(4, 4 + depth):
            objects[n] = b"[%d 0 R]" % (n + 1)
        objects[4 + depth] = b"(end)"
        doc = open_objects(objects)
        built = doc.build(IndirectReference(4, 0), lazy=False)
        self.assertEqual(len(built), 1)


if __name__ == "__main__":
    unittest.main()
