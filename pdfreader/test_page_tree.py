import unittest

from .exceptions import ParserException
from .page_tree import PageTreeIndex
from .types.objects import Catalog, DictBasedObject, Page, PageTreeNode
from .viewer.resources import Resources
from .types.native import IndirectReference


class FakeDocument(object):
    def __init__(self, root):
        self.root = Catalog(self, {"Type": "Catalog", "Pages": root})

    def build(self, obj, visited=None, lazy=True):
        return obj


def page(document, number, parent=None):
    values = {"Type": "Page", "Number": number}
    if parent is not None:
        values["Parent"] = parent
    return Page(document, values)


def node(document, children, parent=None):
    values = {"Type": "Pages", "Kids": children, "Count": len(children)}
    if parent is not None:
        values["Parent"] = parent
    result = PageTreeNode(document, values)
    for child in children:
        if isinstance(child, (Page, PageTreeNode)):
            dict.__setitem__(child, "Parent", result)
            child._cache.pop("Parent", None)
    return result


class PageTreeIndexTest(unittest.TestCase):
    def make_document(self, page_count=256, branch_size=16):
        document = FakeDocument.__new__(FakeDocument)
        leaves = []
        next_number = 1
        while next_number <= page_count:
            children = [
                page(document, number)
                for number in range(
                    next_number,
                    min(next_number + branch_size, page_count + 1),
                )
            ]
            leaves.append(node(document, children))
            next_number += branch_size
        root = node(document, leaves)
        FakeDocument.__init__(document, root)
        return document

    def test_construction_does_not_resolve_page_tree_root(self):
        document = self.make_document(page_count=2)
        document.root._cache.clear()

        index = PageTreeIndex(document)

        self.assertNotIn("Pages", document.root._cache)
        self.assertEqual(0, index.statistics()["nodes_visited"])
        with self.assertRaises(IndexError):
            index.page(0)
        self.assertNotIn("Pages", document.root._cache)
        self.assertEqual(0, index.statistics()["lookups"])
        self.assertEqual(1, index.page(1).Number)
        self.assertIn("Pages", document.root._cache)
        self.assertEqual(1, index.statistics()["lookups"])

    def test_random_lookups_reuse_discovered_pages(self):
        document = self.make_document()
        index = PageTreeIndex(document)

        self.assertEqual(200, index.page(200).Number)
        after_first = index.statistics()
        self.assertEqual(100, index.page(100).Number)
        self.assertEqual(200, index.page(200).Number)

        stats = index.statistics()
        self.assertEqual(200, stats["discovered_pages"])
        self.assertEqual(after_first["children_visited"], stats["children_visited"])
        self.assertEqual(2, stats["cache_hits"])
        self.assertEqual(3, stats["lookups"])

    def test_sequential_iterators_share_progress_without_eager_completion(self):
        document = self.make_document(page_count=20, branch_size=5)
        index = PageTreeIndex(document)
        first = index.pages()

        self.assertEqual([1, 2, 3], [next(first).Number for unused in range(3)])
        self.assertEqual(3, index.statistics()["discovered_pages"])
        self.assertEqual(
            list(range(1, 21)),
            [item.Number for item in index.pages()],
        )
        self.assertEqual(20, index.statistics()["discovered_pages"])

    def test_deep_tree_uses_iterative_traversal(self):
        document = FakeDocument.__new__(FakeDocument)
        child = page(document, 1)
        for unused in range(1100):
            child = node(document, [child])
        FakeDocument.__init__(document, child)

        index = PageTreeIndex(document)

        self.assertEqual(1, index.page(1).Number)
        self.assertEqual(1100, index.statistics()["nodes_visited"])

    def test_cyclic_tree_raises_parser_exception(self):
        document = FakeDocument.__new__(FakeDocument)
        root = node(document, [])
        root.Kids.append(root)
        FakeDocument.__init__(document, root)

        with self.assertRaisesRegex(ParserException, "Cyclic page tree"):
            PageTreeIndex(document).page(1)

    def test_lookup_does_not_resolve_unrelated_page_attributes(self):
        document = self.make_document(page_count=2, branch_size=2)
        target = PageTreeIndex(document).page(2)

        self.assertEqual(2, target.Number)
        self.assertNotIn("Contents", target._cache)
        self.assertNotIn("Resources", target._cache)
        self.assertNotIn("Annots", target._cache)

    def test_lookup_preserves_parent_chain_for_inherited_resources(self):
        document = self.make_document(page_count=1)
        document.root.Pages["Resources"] = {
            "Font": {"InheritedFont": "font-object"}
        }

        target = PageTreeIndex(document).page(1)
        resources = Resources.from_page(target)

        self.assertEqual("font-object", resources.Font["InheritedFont"])

    def test_resources_preserve_indirect_font_identity(self):
        document = self.make_document(page_count=1)
        reference = IndirectReference(12, 0)
        document.build = lambda obj, visited=None, lazy=True: (
            "font-object" if isinstance(obj, IndirectReference) else obj
        )
        document.root.Pages["Resources"] = {
            "Font": DictBasedObject(
                document, {"InheritedFont": reference}
            )
        }

        resources = Resources.from_page(PageTreeIndex(document).page(1))

        self.assertEqual("font-object", resources.Font["InheritedFont"])
        self.assertIs(
            resources.font_reference("InheritedFont"),
            reference,
        )

    def test_missing_and_non_positive_pages_raise_index_error(self):
        index = PageTreeIndex(self.make_document(page_count=2))

        for number in (0, -1, 3, 100):
            with self.assertRaises(IndexError):
                index.page(number)

    def test_explicit_invalidation_restarts_after_in_place_mutation(self):
        document = self.make_document(page_count=2, branch_size=2)
        index = PageTreeIndex(document)
        self.assertEqual(2, index.page(2).Number)

        root = document.root.Pages
        replacement = page(document, 99, root)
        root.Kids[:] = [replacement]
        index.invalidate()

        self.assertEqual(99, index.page(1).Number)
        self.assertEqual(1, index.statistics()["generation"])
        with self.assertRaises(IndexError):
            index.page(2)

    def test_invalidation_before_first_lookup_stays_lazy(self):
        document = self.make_document(page_count=2)
        document.root._cache.clear()
        index = PageTreeIndex(document)

        index.invalidate()

        self.assertNotIn("Pages", document.root._cache)
        self.assertEqual(0, index.statistics()["nodes_visited"])
        self.assertEqual(1, index.statistics()["generation"])

    def test_invalidation_observes_root_replacement_before_first_lookup(self):
        document = self.make_document(page_count=2, branch_size=2)
        old_root = document.root.Pages
        self.assertEqual(1, len(old_root.Kids))
        index = PageTreeIndex(document)

        replacement = node(document, [page(document, 99)])
        document.root["Pages"] = replacement
        index.invalidate()

        self.assertEqual(99, index.page(1).Number)
        self.assertEqual(1, index.statistics()["generation"])

    def test_invalidation_observes_kids_replacement_before_first_lookup(self):
        document = self.make_document(page_count=2, branch_size=2)
        root = document.root.Pages
        self.assertEqual(1, len(root.Kids))
        index = PageTreeIndex(document)

        root["Kids"] = [page(document, 99, root)]
        index.invalidate()

        self.assertEqual(99, index.page(1).Number)
        with self.assertRaises(IndexError):
            index.page(2)

    def test_invalidation_clears_cached_descendant_before_first_lookup(self):
        document = self.make_document(page_count=4, branch_size=2)
        root = document.root.Pages
        first_leaf = root.Kids[0]
        self.assertEqual(2, len(first_leaf.Kids))
        index = PageTreeIndex(document)

        first_leaf["Kids"] = [page(document, 99, first_leaf)]
        index.invalidate()

        self.assertEqual(99, index.page(1).Number)
        self.assertEqual(3, index.page(2).Number)

    def test_invalidation_clears_cached_undiscovered_descendant(self):
        document = self.make_document(page_count=4, branch_size=2)
        index = PageTreeIndex(document)
        self.assertEqual(1, index.page(1).Number)
        root = document.root.Pages
        second_leaf = root.Kids[1]
        self.assertEqual(2, len(second_leaf.Kids))

        second_leaf["Kids"] = [page(document, 99, second_leaf)]
        index.invalidate()

        self.assertEqual(99, index.page(3).Number)
        with self.assertRaises(IndexError):
            index.page(4)

    def test_catalog_replacement_restarts_automatically(self):
        document = self.make_document(page_count=2, branch_size=2)
        index = PageTreeIndex(document)
        self.assertEqual(1, index.page(1).Number)

        replacement = node(document, [page(document, 99)])
        document.root = Catalog(
            document, {"Type": "Catalog", "Pages": replacement}
        )

        self.assertEqual(99, index.page(1).Number)
        self.assertEqual(1, index.statistics()["generation"])

    def test_invalidation_observes_reassigned_kids(self):
        document = self.make_document(page_count=2, branch_size=2)
        index = PageTreeIndex(document)
        self.assertEqual(1, index.page(1).Number)

        root = document.root.Pages
        root["Kids"] = [page(document, 99, root)]
        index.invalidate()

        self.assertEqual(99, index.page(1).Number)
        with self.assertRaises(IndexError):
            index.page(2)

    def test_explicit_invalidation_observes_root_replacement(self):
        document = self.make_document(page_count=2, branch_size=2)
        index = PageTreeIndex(document)
        self.assertEqual(1, index.page(1).Number)

        replacement = node(document, [page(document, 99)])
        document.root["Pages"] = replacement
        index.invalidate()

        self.assertEqual(99, index.page(1).Number)
        self.assertEqual(1, index.statistics()["generation"])


class MalformedKidTest(unittest.TestCase):
    def make_index(self):
        document = FakeDocument.__new__(FakeDocument)
        good = page(document, 1)
        leaf = node(document, [good, None])
        root = node(document, [leaf])
        FakeDocument.__init__(document, root)
        return PageTreeIndex(document)

    def test_malformed_kid_raises_parser_exception_and_can_be_retried(self):
        index = self.make_index()

        self.assertEqual(1, index.page(1).Number)
        for _ in range(2):
            with self.assertRaisesRegex(ParserException, "Malformed page tree"):
                index.page(2)


if __name__ == "__main__":
    unittest.main()
