"""Object model hygiene: dunder lookups, equality, hashing, copy and pickle."""
import copy
import io
import pickle
import unittest

from .. import PDFDocument
from ..viewer.test_glyph_diagnostics import _pdf, _stream
from .native import IndirectObject, IndirectReference, Stream
from .objects import StartXRef, Trailer


def open_document():
    return PDFDocument(io.BytesIO(_pdf({
        1: b"<< /Type /Catalog /Pages 2 0 R >>",
        2: b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        3: b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 10 10] /Extra 4 0 R >>",
        4: _stream(b"abc", prefix=b"/Foo /Bar "),
    })))


class DunderLookupTest(unittest.TestCase):

    def test_dunder_names_are_not_attributes(self):
        document = open_document()
        page = document.page(1)
        for obj in (page, page.MediaBox, page.Extra, document.root,
                    Stream({"Length": 0}, b"")):
            with self.subTest(type=type(obj).__name__):
                self.assertFalse(hasattr(obj, "__some_protocol__"))
                self.assertFalse(hasattr(obj, "__wrapped__"))

    def test_ordinary_missing_names_still_give_none(self):
        document = open_document()
        page = document.page(1)
        self.assertIsNone(page.NoSuchKey)
        self.assertIsNone(page.Extra.NoSuchKey)
        self.assertIsNone(Stream({"Length": 0}, b"").NoSuchKey)
        self.assertEqual(page.MediaBox, [0, 0, 10, 10])

    def test_unset_internals_raise_attribute_error(self):
        document = open_document()
        for obj in (document.page(1), document.page(1).Extra):
            blank = type(obj).__new__(type(obj))
            with self.assertRaises(AttributeError):
                blank.doc
            with self.assertRaises(AttributeError):
                blank._cache


class EqualityTest(unittest.TestCase):

    def test_equality_with_foreign_types_is_false(self):
        ref = IndirectReference(1, 0)
        obj = IndirectObject(1, 0, 5)
        for other in (5, "x", None, [1, 2], object()):
            self.assertFalse(ref == other)
            self.assertTrue(ref != other)
            self.assertFalse(obj == other)
            self.assertFalse(Stream({"Length": 0}, b"") == other)
            self.assertFalse(StartXRef(1) == other)
            self.assertFalse(Trailer({}) == other)
        self.assertNotIn(ref, [1, 2])

    def test_equality_of_references(self):
        self.assertEqual(IndirectReference(1, 0), IndirectReference(1, 0))
        self.assertNotEqual(IndirectReference(1, 0), IndirectReference(1, 1))
        self.assertEqual(IndirectReference(1, 0), IndirectObject(1, 0, None))

    def test_references_and_objects_are_hashable(self):
        self.assertEqual(hash(IndirectReference(3, 1)), hash(IndirectReference(3, 1)))
        self.assertEqual(hash(IndirectObject(3, 1, 5)), hash(IndirectReference(3, 1)))
        self.assertEqual(
            len({IndirectReference(1, 0), IndirectReference(1, 0), IndirectReference(2, 0)}), 2
        )


class CopyAndPickleTest(unittest.TestCase):

    def test_copy_of_a_page(self):
        document = open_document()
        page = document.page(1)
        clone = copy.copy(page)
        self.assertIsNot(clone, page)
        self.assertIs(type(clone), type(page))
        self.assertEqual(clone.MediaBox, [0, 0, 10, 10])
        self.assertIs(clone.doc, document)

    def test_deepcopy_of_a_page_shares_the_document(self):
        document = open_document()
        page = document.page(1)
        clone = copy.deepcopy(page)
        self.assertIs(clone.doc, document)
        self.assertEqual(clone.MediaBox, [0, 0, 10, 10])
        clone["MediaBox"] = [1, 2, 3, 4]
        self.assertEqual(page.MediaBox, [0, 0, 10, 10])
        self.assertEqual(clone.Parent.Type, "Pages")

    def test_copy_of_arrays_and_streams(self):
        document = open_document()
        box = document.page(1).MediaBox
        self.assertEqual(copy.deepcopy(box), [0, 0, 10, 10])
        self.assertEqual(copy.copy(box), [0, 0, 10, 10])
        stream = document.page(1).Extra
        clone = copy.deepcopy(stream)
        self.assertEqual(clone.stream, b"abc")
        self.assertEqual(clone.Foo, "Bar")
        self.assertIs(clone.doc, document)
        self.assertEqual(copy.copy(stream).stream, b"abc")
        stream.dictionary["Self"] = stream
        try:
            looped = copy.deepcopy(stream)
        finally:
            del stream.dictionary["Self"]
        self.assertIs(looped.dictionary["Self"], looped)

    def test_plain_native_objects_copy_and_pickle(self):
        stream = Stream({"Length": 3, "A": 1}, b"abc")
        for clone in (copy.copy(stream), copy.deepcopy(stream), pickle.loads(pickle.dumps(stream))):
            self.assertEqual(clone.stream, b"abc")
            self.assertEqual(clone.A, 1)
        ref = IndirectReference(4, 1)
        self.assertEqual(pickle.loads(pickle.dumps(ref)), ref)

    def test_document_objects_cannot_be_pickled_with_a_clear_error(self):
        document = open_document()
        for obj in (document.page(1), document.page(1).MediaBox, document.page(1).Extra):
            with self.subTest(type=type(obj).__name__):
                with self.assertRaisesRegex(TypeError, "cannot be pickled"):
                    pickle.dumps(obj)


if __name__ == "__main__":
    unittest.main()
