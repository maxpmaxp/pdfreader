import gc
import unittest
import weakref

from ..document import PDFDocument
from .objects import FontDescriptior, ObjectStream, obj_factory
from . import (
    ArrayBasedObject,
    DictBasedObject,
    Image,
    IndirectReference,
    Stream,
    StreamBasedObject,
)


class FakeParser(object):

    def __init__(self):
        self.calls = []

    def locate_object(self, number, generation):
        self.calls.append((number, generation))
        return {"Value": number}


class StreamBasedObjectTests(unittest.TestCase):

    def setUp(self):
        self.document = PDFDocument.__new__(PDFDocument)
        stream = Stream({'Length': 4, 'Type': 'XObject'}, b'data')
        self.source = StreamBasedObject(self.document, stream)

    def assert_wrapper(self, wrapper, expected_type):
        self.assertIsInstance(wrapper, expected_type)
        self.assertIs(wrapper.doc, self.document)
        self.assertIs(wrapper.dictionary, self.source.dictionary)
        self.assertEqual(wrapper.stream, b'data')
        self.assertEqual(wrapper._cache, {})

    def test_from_stream_returns_initialized_wrapper(self):
        wrapper = StreamBasedObject.from_stream(self.source)

        self.assert_wrapper(wrapper, StreamBasedObject)

    def test_from_stream_honors_requested_subclass(self):
        wrapper = Image.from_stream(self.source)

        self.assert_wrapper(wrapper, Image)

    def test_bounded_mode_does_not_retain_resolved_attributes(self):
        self.document._cache_resolved_children = False
        self.document._resolved_objects = {}
        self.document.parser = FakeParser()
        stream = Stream(
            {'Length': 4, 'Parent': IndirectReference(1, 0)}, b'data'
        )
        source = StreamBasedObject(self.document, stream)

        self.assertEqual(1, source.Parent['Value'])
        self.assertEqual({}, source._cache)


class ArrayBasedObjectTests(unittest.TestCase):

    def setUp(self):
        self.parser = FakeParser()
        self.document = PDFDocument.__new__(PDFDocument)
        self.document._resolved_objects = {}
        self.document.parser = self.parser
        self.values = ArrayBasedObject(
            self.document,
            [
                IndirectReference(1, 0),
                IndirectReference(2, 0),
                IndirectReference(3, 0),
            ],
        )

    def test_indexing_and_slicing_resolve_only_selected_items(self):
        self.assertEqual(2, self.values[1]["Value"])
        self.assertEqual([(2, 0)], self.parser.calls)

        self.assertEqual([1, 2], [item["Value"] for item in self.values[:2]])
        self.assertEqual([(2, 0), (1, 0)], self.parser.calls)

    def test_iteration_containment_and_equality_remain_list_like(self):
        expected = [
            DictBasedObject(self.document, Value=number)
            for number in (1, 2, 3)
        ]

        self.assertIn(expected[1], self.values)
        self.assertEqual([(1, 0), (2, 0)], self.parser.calls)
        self.assertEqual(expected, self.values)
        self.assertEqual(self.values, expected)
        self.assertEqual([1, 2, 3], [item["Value"] for item in self.values])
        self.assertEqual([(1, 0), (2, 0), (3, 0)], self.parser.calls)
        self.assertNotEqual(self.values, object())
        self.assertEqual(1, self.values.count(expected[0]))
        self.assertEqual(2, self.values.index(expected[2]))
        self.assertEqual(expected, self.values.copy())
        self.assertEqual(repr(expected), repr(self.values))

    def test_inherited_sequence_operations_expose_resolved_values(self):
        expected = [
            DictBasedObject(self.document, Value=number)
            for number in (1, 2, 3)
        ]

        self.assertEqual(list(reversed(expected)), list(reversed(self.values)))
        self.assertEqual(expected + [4], self.values + [4])
        self.assertEqual([0] + expected, [0] + self.values)
        other = ArrayBasedObject(
            self.document,
            [IndirectReference(4, 0), IndirectReference(5, 0)],
        )
        self.assertEqual(expected + [{"Value": 4}, {"Value": 5}], self.values + other)
        self.assertEqual(expected * 2, self.values * 2)
        self.assertEqual(expected * 2, 2 * self.values)
        self.assertLess(self.values, expected + [4])
        self.assertLessEqual(self.values, expected)
        self.assertGreater(self.values, expected[:-1])
        self.assertGreaterEqual(self.values, expected)

    def test_equality_retains_list_type_semantics(self):
        self.assertNotEqual(self.values, (1, 2, 3))
        self.assertNotEqual(self.values, iter((1, 2, 3)))
        with self.assertRaises(TypeError):
            self.values < (1, 2, 3)

    def test_iterators_match_list_mutation_semantics(self):
        forward = iter(self.values)
        self.assertEqual(1, next(forward)["Value"])
        self.values.append(IndirectReference(4, 0))
        self.assertEqual([2, 3, 4], [item["Value"] for item in forward])

        shrinking = iter(self.values)
        self.assertEqual(1, next(shrinking)["Value"])
        del self.values[:]
        self.assertEqual([], list(shrinking))

        values = ArrayBasedObject(
            self.document,
            [
                IndirectReference(1, 0),
                IndirectReference(2, 0),
                IndirectReference(3, 0),
            ],
        )
        backward = reversed(values)
        values.append(IndirectReference(4, 0))
        self.assertEqual([3, 2, 1], [item["Value"] for item in backward])

        values = ArrayBasedObject(
            self.document,
            [
                IndirectReference(1, 0),
                IndirectReference(2, 0),
                IndirectReference(3, 0),
            ],
        )
        backward = reversed(values)
        self.assertEqual(3, next(backward)["Value"])
        values.append(IndirectReference(4, 0))
        self.assertEqual([2, 1], [item["Value"] for item in backward])

        values = ArrayBasedObject(
            self.document,
            [
                IndirectReference(1, 0),
                IndirectReference(2, 0),
                IndirectReference(3, 0),
            ],
        )
        backward = reversed(values)
        self.assertEqual(3, next(backward)["Value"])
        del values[1:]
        self.assertEqual([], list(backward))

    def test_mutation_uses_resolved_values_and_accepts_new_references(self):
        popped = self.values.pop(0)
        self.values.append(IndirectReference(4, 0))
        self.values[0] = IndirectReference(5, 0)

        self.assertEqual(1, popped["Value"])
        self.assertEqual(5, self.values[0]["Value"])
        self.assertEqual(4, self.values[-1]["Value"])
        self.values.remove(self.values[0])
        self.assertEqual([3, 4], [item["Value"] for item in self.values])

        other = ArrayBasedObject(
            self.document,
            [IndirectReference(6, 0), IndirectReference(7, 0)],
        )
        self.values += other
        self.assertEqual([3, 4, 6, 7], [item["Value"] for item in self.values])

    def test_list_errors_and_sort_remain_compatible(self):
        empty = ArrayBasedObject(self.document, [])
        with self.assertRaisesRegex(IndexError, "pop from empty list"):
            empty.pop()
        with self.assertRaises(ValueError):
            self.values.index({"Value": 99})

        values = ArrayBasedObject(self.document, [3, 1, 2])
        values.sort()
        self.assertEqual([1, 2, 3], values)

    def test_build_wraps_nested_array_without_resolving_its_items(self):
        wrapped = self.document.build(
            [IndirectReference(1, 0), IndirectReference(2, 0)]
        )

        self.assertIsInstance(wrapped, ArrayBasedObject)
        self.assertEqual([], self.parser.calls)
        self.assertEqual(1, wrapped[0]["Value"])
        self.assertEqual([(1, 0)], self.parser.calls)

    def test_bounded_mode_does_not_replace_or_retain_lazy_items(self):
        self.document._cache_resolved_children = False

        child = self.values[0]

        self.assertEqual(1, child['Value'])
        raw = super(ArrayBasedObject, self.values).__getitem__(0)
        self.assertIsInstance(raw, IndirectReference)


class DictBasedObjectMutationTests(unittest.TestCase):

    def setUp(self):
        self.parser = FakeParser()
        self.document = PDFDocument.__new__(PDFDocument)
        self.document._resolved_objects = {}
        self.document.parser = self.parser
        self.values = DictBasedObject(
            self.document,
            Value=IndirectReference(1, 0),
            Other=IndirectReference(2, 0),
        )

    def test_set_and_delete_invalidate_resolved_values(self):
        self.assertEqual(1, self.values["Value"]["Value"])

        self.values["Value"] = IndirectReference(3, 0)
        self.assertEqual(3, self.values["Value"]["Value"])
        del self.values["Value"]

        self.assertNotIn("Value", self.values)
        with self.assertRaises(KeyError):
            self.values["Value"]

    def test_pop_and_popitem_remove_underlying_values_and_cache(self):
        resolved = self.values["Value"]

        self.assertIs(resolved, self.values.pop("Value"))
        self.assertNotIn("Value", self.values)
        key, value = self.values.popitem()
        self.assertEqual("Other", key)
        self.assertEqual(2, value["Value"])
        self.assertEqual({}, self.values)

    def test_update_clear_and_setdefault_never_return_stale_values(self):
        self.assertEqual(1, self.values["Value"]["Value"])
        self.values.update(Value=IndirectReference(3, 0))

        self.assertEqual(3, self.values["Value"]["Value"])
        self.assertEqual(4, self.values.setdefault(
            "New", IndirectReference(4, 0)
        )["Value"])
        self.assertIs(self.values["New"], self.values.setdefault(
            "New", IndirectReference(5, 0)
        ))
        self.values.clear()
        self.assertEqual({}, self.values)
        self.assertEqual({}, self.values._cache)

    def test_in_place_union_invalidates_cached_values(self):
        self.assertEqual(1, self.values["Value"]["Value"])

        self.values |= {"Value": IndirectReference(3, 0)}

        self.assertEqual(3, self.values["Value"]["Value"])

    def test_bounded_mode_releases_children_after_top_level_eviction(self):
        self.document._cache_resolved_children = False
        self.document._resolved_objects = {}
        child = self.values['Value']
        child_ref = weakref.ref(child)

        self.assertEqual({}, self.values._cache)
        del self.document._resolved_objects[1, 0]
        del child
        gc.collect()

        self.assertIsNone(child_ref())


class DictBasedObjectTests(unittest.TestCase):

    def make_values(self):
        document = PDFDocument.__new__(PDFDocument)
        document._resolved_objects = {}
        document.parser = FakeParser()
        return DictBasedObject(
            document,
            First=IndirectReference(1, 0),
            Second=IndirectReference(2, 0),
        )

    def test_assignment_invalidates_only_the_replaced_cached_value(self):
        values = self.make_values()
        first = values.First
        second = values.Second

        values["First"] = IndirectReference(3, 0)

        self.assertEqual(3, values.First.Value)
        self.assertIs(second, values.Second)
        self.assertIsNot(first, values.First)

    def test_update_and_in_place_union_invalidate_replaced_values(self):
        values = self.make_values()
        first = values.First

        values.update(First=IndirectReference(3, 0))
        self.assertEqual(3, values.First.Value)
        self.assertIsNot(first, values.First)

        values.__ior__({"First": IndirectReference(4, 0)})
        self.assertEqual(4, values.First.Value)

    def test_delete_pop_and_popitem_remove_cached_values(self):
        values = self.make_values()
        values.First
        del values["First"]
        self.assertNotIn("First", values)
        self.assertNotIn("First", values._cache)

        second = values.Second
        self.assertIs(second, values.pop("Second"))
        self.assertNotIn("Second", values._cache)

        values.update(
            First=IndirectReference(1, 0),
            Second=IndirectReference(2, 0),
        )
        values.First
        key, unused_value = values.popitem()
        self.assertNotIn(key, values)
        self.assertNotIn(key, values._cache)

    def test_clear_and_setdefault_keep_cache_coherent(self):
        values = self.make_values()
        second = values.Second

        self.assertIs(second, values.setdefault("Second"))
        self.assertEqual(
            3,
            values.setdefault("Third", IndirectReference(3, 0)).Value,
        )
        values.clear()

        self.assertEqual({}, values)
        self.assertEqual({}, values._cache)


class TypeDispatchTests(unittest.TestCase):
    """The /Type values that select a specialised wrapper class."""

    def test_object_stream_type_selects_object_stream(self):
        stream = Stream({'Length': 4, 'Type': 'ObjStm'}, b'data')
        self.assertIsInstance(obj_factory(None, stream), ObjectStream)

    def test_font_descriptor_type_selects_font_descriptor(self):
        descriptor = obj_factory(None, {'Type': 'FontDescriptor', 'FontName': 'Example'})
        self.assertIsInstance(descriptor, FontDescriptior)


if __name__ == "__main__":
    unittest.main()
