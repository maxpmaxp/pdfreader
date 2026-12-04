import os
import tempfile
import unittest

from .cache import CacheLimits, LRUCache
from .document import PDFDocument
from .exceptions import PDFException
from .registry import Registry
from .types import (
    Array, ArrayBasedObject, Catalog, DictBasedObject, Dictionary,
    IndirectObject, IndirectReference, Page, PageTreeNode, String, null,
)


class FakeParser(object):
    def __init__(self, objects):
        self.objects = objects
        self.calls = []

    def locate_object(self, num, gen):
        self.calls.append((num, gen))
        return self.objects[num, gen]


class PDFDocumentTest(unittest.TestCase):
    def setUp(self):
        self.page_ref = IndirectReference(1, 0)
        self.pages_ref = IndirectReference(2, 0)
        self.document = PDFDocument.__new__(PDFDocument)
        self.document._resolved_objects = LRUCache()
        self.document._cache_resolved_children = True
        self.document.parser = FakeParser({
            (1, 0): {'Type': 'Page', 'Parent': self.pages_ref},
            (2, 0): {'Type': 'Pages', 'Kids': [self.page_ref]},
        })
        self.document.root = Catalog(
            self.document, {"Type": "Catalog", "Pages": self.pages_ref}
        )
        from .page_tree import PageTreeIndex
        self.document._page_tree_index = PageTreeIndex(self.document)

    def test_lazy_indirect_objects_have_stable_identity(self):
        page = self.document.build(self.page_ref)

        self.assertIsInstance(page, Page)
        self.assertIsInstance(page.Parent, PageTreeNode)
        self.assertIs(page.Parent.Kids[0], page)
        self.assertIs(self.document.build(self.page_ref), page)

    def test_lazy_resolution_preserves_dictionary_repr(self):
        page = self.document.build(self.page_ref)
        expected = "{'Type': 'Page', 'Parent': <IndirectReference:n=2,g=0>}"

        self.assertEqual(repr(page), expected)
        _ = page.Parent
        self.assertEqual(repr(page), expected)

    def test_page_lookup_reuses_progressive_index(self):
        page = self.document.page(1)

        self.assertIs(self.document.page(1), page)
        self.assertEqual(1, self.document.page_tree_statistics["discovered_pages"])
        self.assertEqual(1, self.document.page_tree_statistics["cache_hits"])

    def test_page_lookup_preserves_missing_page_behavior(self):
        for number in (0, 2):
            with self.assertRaises(IndexError):
                self.document.page(number)

    def test_bounded_resolved_objects_reload_without_changing_values(self):
        self.document._resolved_objects = LRUCache(1)

        first = self.document.build(self.page_ref)
        parent = first.Parent
        reloaded = self.document.build(self.page_ref)

        self.assertEqual(first, reloaded)
        self.assertIsNot(first, reloaded)
        self.assertEqual("Pages", parent.Type)
        self.assertEqual([(1, 0), (2, 0), (1, 0)], self.document.parser.calls)
        self.assertEqual(1, len(self.document._resolved_objects))
        self.assertEqual(2, self.document._resolved_objects.statistics["evictions"])

    def test_bounded_page_lookup_does_not_displace_resolved_objects(self):
        self.document.cache_limits = CacheLimits(
            resolved_objects=2, pages=1
        )
        self.document._cache_resolved_children = False
        self.document._resolved_objects = LRUCache(2)
        from .page_tree import PageTreeIndex
        self.document._page_tree_index = PageTreeIndex(self.document)

        self.document.page(1)
        retained = object()
        self.document._resolved_objects[(99, 0)] = retained
        before = self.document._resolved_objects.statistics

        self.document.page(1)

        self.assertIs(
            retained, self.document._resolved_objects[(99, 0)]
        )
        self.assertIn((2, 0), self.document._resolved_objects)
        after = self.document._resolved_objects.statistics
        self.assertEqual(before["evictions"], after["evictions"])
        self.assertEqual(2, after["size"])

    def test_constructor_defaults_keep_all_cache_limits_unbounded(self):
        limits = CacheLimits()

        self.assertTrue(all(
            getattr(limits, name) is None for name in limits.names
        ))

    def test_clear_caches_clears_wrapper_local_children(self):
        self.document._resolved_objects = LRUCache(2)
        self.document.root = DictBasedObject(
            self.document,
            Items=ArrayBasedObject(self.document, [self.page_ref]),
        )
        page = self.document.root.Items[0]
        self.assertTrue(self.document.root._cache)
        self.document.registry = type('RegistryStub', (), {
            'known_indirect_objects': {},
            'clear_cache': lambda instance: None,
        })()

        self.document.clear_caches()

        self.assertEqual({}, self.document.root._cache)
        self.assertEqual({}, self.document._resolved_objects)
        items = super(
            DictBasedObject, self.document.root
        ).__getitem__('Items')
        raw_items = super(ArrayBasedObject, items).__getitem__(0)
        self.assertIsInstance(raw_items, IndirectReference)
        self.assertIsNot(page, self.document.root.Items[0])


class LocateEncryptByRefTest(unittest.TestCase):
    FALSEY = (null, False, 0, String(), Array(), Dictionary())
    STAGES = ('registry', 'xref', 'backwards', 'located')

    class StubParser(object):
        """Registers ``value`` as object 7 0 when ``found_by`` is called."""

        def __init__(self, found_by=None, value=None):
            self.registry = Registry()
            self.found_by = found_by
            self.value = value
            self.calls = []

        def lookup(self, stage):
            self.calls.append(stage)
            if stage != self.found_by:
                return None
            self.registry.register(IndirectObject(7, 0, self.value))
            return self.value

        def locate_object_in_registry(self, num, gen):
            return self.lookup('registry')

        def locate_object_by_xref(self, num, gen):
            return self.lookup('xref')

        def locate_backwards_from_trailer(self, num, gen):
            return self.lookup('backwards')

        def locate_object(self, num, gen):
            return self.lookup('located')

    def locate(self, parser):
        document = PDFDocument.__new__(PDFDocument)
        document.parser = parser
        return document.locate_encrypt_by_ref(IndirectReference(7, 0))

    def test_registered_falsey_values_stop_the_lookup_chain(self):
        for stage in self.STAGES[:3]:
            for value in self.FALSEY:
                with self.subTest(stage=stage, value=value):
                    parser = self.StubParser(stage, value)

                    result = self.locate(parser)

                    expected = self.STAGES[:self.STAGES.index(stage) + 1]
                    self.assertEqual(parser.calls, list(expected))
                    self.assertEqual(result, value)

    def test_missing_object_falls_through_to_locate_object(self):
        parser = self.StubParser('located', Dictionary(Type='Encrypt'))

        result = self.locate(parser)

        self.assertEqual(parser.calls, list(self.STAGES))
        self.assertEqual(result, {'Type': 'Encrypt'})


def _minimal_pdf():
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 10 10] >>",
    ]
    out = b"%PDF-1.4\n"
    offsets = []
    for number, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % number + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 4\n0000000000 65535 f \n"
    out += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    out += b"trailer\n<< /Size 4 /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % xref
    return out


class SmallFileOnDiskTest(unittest.TestCase):
    """Inputs shorter than the 1024-byte tail window behave like in-memory ones."""

    def write(self, data):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        path = os.path.join(directory.name, "input.pdf")
        with open(path, "wb") as target:
            target.write(data)
        return path

    def test_a_valid_pdf_under_1024_bytes_opens_from_disk(self):
        data = _minimal_pdf()
        self.assertLess(len(data), 1024)
        path = self.write(data)
        for use_mmap in (False, True):
            with self.subTest(use_mmap=use_mmap):
                with open(path, "rb") as stream:
                    doc = PDFDocument(stream, use_mmap=use_mmap)
                    self.assertEqual(len(list(doc.pages())), 1)

    def test_a_truncated_pdf_raises_a_pdf_exception_from_disk(self):
        sample = os.path.join(
            os.path.dirname(os.path.dirname(__file__)),
            "doc", "examples", "pdfs", "library-annual-report.pdf",
        )
        with open(sample, "rb") as source:
            data = source.read()
        for size in (0, 1, 8, 500, 1023):
            path = self.write(data[:size])
            with self.subTest(size=size):
                with open(path, "rb") as stream:
                    with self.assertRaises(PDFException):
                        PDFDocument(stream)


if __name__ == '__main__':
    unittest.main()
