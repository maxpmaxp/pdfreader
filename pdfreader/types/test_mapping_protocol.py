import os
import unittest

from .. import PDFDocument
from .native import IndirectReference
from .objects import DictBasedObject

SAMPLE = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
    "doc", "examples", "pdfs", "annotated-garden-notice.pdf",
)


class DictBasedObjectMappingTestCase(unittest.TestCase):

    def setUp(self):
        self.stream = open(SAMPLE, "rb")
        self.addCleanup(self.stream.close)
        self.page = next(iter(PDFDocument(self.stream).pages()))

    def assertResolved(self, mapping):
        self.assertIn("Parent", mapping)
        self.assertIn("Resources", mapping)
        for key, value in mapping.items():
            self.assertNotIsInstance(value, IndirectReference, key)

    def test_dict_resolves_references(self):
        self.assertResolved(dict(self.page))

    def test_unpacking_resolves_references(self):
        self.assertResolved({**self.page})

    def test_copy_resolves_references(self):
        copied = self.page.copy()
        self.assertIs(type(copied), dict)
        self.assertResolved(copied)

    def test_update_resolves_references(self):
        target = {}
        target.update(self.page)
        self.assertResolved(target)

    def test_all_access_paths_agree(self):
        for key in self.page:
            expected = self.page[key]
            self.assertEqual(dict(self.page)[key], expected)
            self.assertEqual(self.page.get(key), expected)
        self.assertEqual(list(self.page), list(self.page.keys()))

    def test_copy_is_independent_of_the_page(self):
        copied = self.page.copy()
        copied["Extra"] = 1
        self.assertNotIn("Extra", self.page)

    def test_still_a_dict_based_object(self):
        self.assertIsInstance(self.page, DictBasedObject)
        self.assertEqual(len(dict(self.page)), len(self.page))


if __name__ == "__main__":
    unittest.main()
