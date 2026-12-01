import unittest

from .document import PDFDocument
from .types import IndirectReference, Page, PageTreeNode


class FakeParser(object):
    def __init__(self, objects):
        self.objects = objects

    def locate_object(self, num, gen):
        return self.objects[num, gen]


class PDFDocumentTest(unittest.TestCase):
    def setUp(self):
        self.page_ref = IndirectReference(1, 0)
        self.pages_ref = IndirectReference(2, 0)
        self.document = PDFDocument.__new__(PDFDocument)
        self.document._resolved_objects = {}
        self.document.parser = FakeParser({
            (1, 0): {'Type': 'Page', 'Parent': self.pages_ref},
            (2, 0): {'Type': 'Pages', 'Kids': [self.page_ref]},
        })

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


if __name__ == '__main__':
    unittest.main()
