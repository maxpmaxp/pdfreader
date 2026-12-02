import unittest

from .cache import CacheLimits, LRUCache
from .document import PDFDocument
from .types import (
    ArrayBasedObject, Catalog, DictBasedObject, IndirectReference, Page,
    PageTreeNode,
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


if __name__ == '__main__':
    unittest.main()
