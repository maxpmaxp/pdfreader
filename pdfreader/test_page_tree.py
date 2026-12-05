import logging
import unittest
from io import BytesIO

from . import PDFDocument, SimplePDFViewer
from .exceptions import PDFException, ParserException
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

    def test_malformed_kid_is_skipped_with_a_warning(self):
        index = self.make_index()

        self.assertEqual(1, index.page(1).Number)
        with self.assertLogs("pdfreader.page_tree", "WARNING"):
            with self.assertRaises(IndexError):
                index.page(2)


def build_pdf(root, pages="<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
              extra=()):
    """Build a minimal PDF whose catalog, page tree and page are given."""
    objects = [
        (1, root),
        (2, pages),
        (3, "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 10 10] "
            "/Contents 4 0 R >>"),
        (4, "<< /Length 0 >>\nstream\n\nendstream"),
    ] + list(extra)
    out = b"%PDF-1.4\n"
    offsets = []
    for number, body in objects:
        offsets.append(len(out))
        out += "{} 0 obj\n{}\nendobj\n".format(number, body).encode("ascii")
    xref = len(out)
    out += "xref\n0 {}\n0000000000 65535 f \n".format(
        len(objects) + 1).encode("ascii")
    for offset in offsets:
        out += "{:010d} 00000 n \n".format(offset).encode("ascii")
    return out + (
        "trailer\n<< /Root 1 0 R /Size {} >>\nstartxref\n{}\n%%EOF\n"
    ).format(len(objects) + 1, xref).encode("ascii")


CATALOG = "<< /Type /Catalog /Pages 2 0 R >>"


class DamagedCatalogTest(unittest.TestCase):
    def setUp(self):
        logging.disable(logging.CRITICAL)
        self.addCleanup(logging.disable, logging.NOTSET)

    def assert_documented_error(self, data):
        for _ in range(2):  # a failed lookup must keep failing
            with PDFDocument(BytesIO(data)) as document:
                with self.assertRaises(ParserException) as raised:
                    list(document.pages())
                self.assertTrue(raised.exception.recovery_action)
                with self.assertRaises(PDFException):
                    document.page(1)
        with self.assertRaises(PDFException):
            with SimplePDFViewer(BytesIO(data)) as viewer:
                viewer.navigate(1)

    def test_catalog_shapes(self):
        shapes = {
            "root is an integer": "42",
            "root is an array": "[1 2]",
            "root is null": "null",
            "Pages missing": "<< /Type /Catalog >>",
            "Pages null": "<< /Type /Catalog /Pages null >>",
            "Pages integer": "<< /Type /Catalog /Pages 7 >>",
            "Pages name": "<< /Type /Catalog /Pages /X >>",
            "Pages array": "<< /Type /Catalog /Pages [3 0 R] >>",
            "Pages dangling": "<< /Type /Catalog /Pages 99 0 R >>",
            "Pages is the catalog": "<< /Type /Catalog /Pages 1 0 R >>",
        }
        for name, root in shapes.items():
            with self.subTest(name):
                self.assert_documented_error(build_pdf(root))

    def test_page_tree_node_shapes(self):
        shapes = {
            "Kids missing": "<< /Type /Pages /Count 1 >>",
            "Kids null": "<< /Type /Pages /Kids null /Count 1 >>",
            "Kids integer": "<< /Type /Pages /Kids 5 /Count 1 >>",
            "Kids name": "<< /Type /Pages /Kids /Foo /Count 1 >>",
            "Kids dictionary": "<< /Type /Pages /Kids << /A 1 >> /Count 1 >>",
            "Kids is a node reference loop": "<< /Type /Pages /Kids [2 0 R] >>",
        }
        for name, pages in shapes.items():
            with self.subTest(name):
                self.assert_documented_error(build_pdf(CATALOG, pages))

    def test_child_node_with_bad_kids_does_not_skip_on_retry(self):
        data = build_pdf(
            CATALOG,
            "<< /Type /Pages /Kids [5 0 R 3 0 R] /Count 2 >>",
            extra=[(5, "<< /Type /Pages /Kids 7 >>")],
        )
        with PDFDocument(BytesIO(data)) as document:
            for _ in range(2):
                with self.assertRaises(ParserException):
                    document.page(1)

    def test_wrong_count_is_ignored(self):
        for count in ("99", "-3", "(x)", "null"):
            with self.subTest(count):
                data = build_pdf(
                    CATALOG,
                    "<< /Type /Pages /Kids [3 0 R] /Count {} >>".format(count),
                )
                with PDFDocument(BytesIO(data)) as document:
                    self.assertEqual(1, len(list(document.pages())))

    def test_valid_documents_are_unchanged(self):
        with PDFDocument(BytesIO(build_pdf(CATALOG))) as document:
            self.assertEqual(1, len(list(document.pages())))
            self.assertEqual("Page", document.page(1).Type)
        direct = build_pdf(
            "<< /Type /Catalog /Pages << /Type /Pages /Kids [3 0 R] "
            "/Count 1 >> >>"
        )
        with PDFDocument(BytesIO(direct)) as document:
            self.assertEqual(1, len(list(document.pages())))

    def test_failed_reset_leaves_index_retryable(self):
        document = FakeDocument.__new__(FakeDocument)
        document.root = Catalog(document, {"Type": "Catalog"})
        index = PageTreeIndex(document)
        for _ in range(2):
            with self.assertRaisesRegex(ParserException, "/Pages"):
                index.page(1)


class PageTreeShapeTest(unittest.TestCase):

    def page_numbers(self, data):
        with PDFDocument(BytesIO(data)) as document:
            return [
                dict.get(page, "MediaBox")[2] for page in document.pages()
            ]

    def test_shared_interior_node_is_not_a_cycle(self):
        data = build_pdf(
            CATALOG,
            "<< /Type /Pages /Kids [5 0 R 5 0 R 3 0 R] /Count 2 >>",
            extra=[(5, "<< /Type /Pages /Parent 2 0 R /Kids [3 0 R] "
                       "/Count 1 >>")],
        )
        with self.assertLogs("pdfreader.page_tree", "WARNING"):
            # the repeated node counts once, then the page after it
            self.assertEqual([10, 10], self.page_numbers(data))

    def test_ancestor_cycles_are_still_reported(self):
        for name, kids in (
            ("self", "[5 0 R]"),
            ("parent", "[2 0 R]"),
        ):
            with self.subTest(name):
                data = build_pdf(
                    CATALOG,
                    "<< /Type /Pages /Kids [5 0 R] /Count 1 >>",
                    extra=[(5, "<< /Type /Pages /Kids {} >>".format(kids))],
                )
                with PDFDocument(BytesIO(data)) as document:
                    with self.assertRaisesRegex(ParserException, "Cyclic"):
                        list(document.pages())

    def test_repeated_nodes_do_not_multiply_the_work(self):
        depth = 40
        extra = [
            (10 + n, "<< /Type /Pages /Kids [{0} 0 R {0} 0 R] >>".format(
                11 + n))
            for n in range(depth)
        ]
        extra.append((10 + depth, "<< /Type /Pages /Kids [3 0 R] >>"))
        data = build_pdf(
            CATALOG, "<< /Type /Pages /Kids [10 0 R] /Count 1 >>", extra=extra
        )
        with self.assertLogs("pdfreader.page_tree", "WARNING"):
            self.assertEqual([10], self.page_numbers(data))

    def test_missing_type_is_inferred_for_pages_and_nodes(self):
        page = "<< /Parent 5 0 R /MediaBox [0 0 20 20] >>"
        for label, extra in (
            ("untyped page", [(5, "<< /Type /Pages /Kids [6 0 R] >>"),
                              (6, page)]),
            ("untyped node and page", [(5, "<< /Kids [6 0 R] >>"),
                                       (6, page)]),
        ):
            with self.subTest(label):
                data = build_pdf(
                    CATALOG, "<< /Type /Pages /Kids [3 0 R 5 0 R] >>",
                    extra=extra,
                )
                with PDFDocument(BytesIO(data)) as document:
                    pages = list(document.pages())
                    self.assertEqual(2, len(pages))
                    self.assertIsInstance(pages[1], Page)
                    self.assertIs(pages[1], document.page(2))
                    self.assertEqual(20, pages[1].MediaBox[2])

    def test_bad_kids_entries_are_skipped_and_later_pages_stay_reachable(self):
        bad = {
            "missing object": "99 0 R",
            "integer": "7",
            "null": "null",
            "name": "/Foo",
            "other dictionary": "5 0 R",
        }
        for name, entry in bad.items():
            with self.subTest(name):
                data = build_pdf(
                    CATALOG,
                    "<< /Type /Pages /Kids [{} 3 0 R] /Count 1 >>".format(
                        entry),
                    extra=[(5, "<< /Type /Font /Subtype /Type1 >>")],
                )
                with self.assertLogs("pdfreader.page_tree", "WARNING"):
                    self.assertEqual([10], self.page_numbers(data))

    def test_page_number_must_be_an_integer(self):
        with PDFDocument(BytesIO(build_pdf(CATALOG))) as document:
            for value in (True, False, 1.0, "1", None):
                with self.subTest(value=value):
                    with self.assertRaises(TypeError):
                        document.page(value)
            self.assertEqual("Page", document.page(1).Type)

    def test_closed_document_raises_a_pdf_exception(self):
        from .exceptions import NavigationException

        data = build_pdf(CATALOG)
        for use_before in (False, True):
            with self.subTest(use_before=use_before):
                document = PDFDocument(BytesIO(data))
                if use_before:
                    list(document.pages())
                    document.metadata
                document.close()
                with self.assertRaises(NavigationException):
                    document.page(1)
                with self.assertRaises(NavigationException):
                    document.pages()
                with self.assertRaises(NavigationException):
                    document.metadata
                self.assertIsInstance(
                    NavigationException("x"), PDFException)


if __name__ == "__main__":
    unittest.main()
