import unittest

from .native import Stream
from .xref import (
    TYPE_FREE,
    TYPE_IN_USE,
    CompressedObjEntry,
    XRef,
    XRefEntry,
)


def xref_stream(widths, rows, index=None, size=None):
    data = b''.join(
        b''.join(value.to_bytes(width, 'big') for value, width in zip(row, widths) if width)
        for row in rows
    )
    info = {'Length': len(data), 'W': widths, 'Size': size if size is not None else len(rows)}
    if index is not None:
        info['Index'] = index
    return Stream(info, data)


class XRefStreamTest(unittest.TestCase):
    def test_all_index_ranges_define_object_numbers(self):
        stream = xref_stream(
            [1, 2, 1],
            [
                (1, 100, 0),
                (2, 9, 3),
                (0, 0, 7),
                (1, 400, 2),
            ],
            index=[5, 2, 20, 2],
            size=22,
        )

        xref = XRef.from_stream(stream)

        self.assertEqual(xref.in_use[5].offset, 100)
        self.assertEqual(xref.compressed[6].object_stream_number, 9)
        self.assertEqual(xref.compressed[6].index, 3)
        self.assertEqual(xref.free[20].generation, 7)
        self.assertEqual(xref.in_use[21].offset, 400)

    def test_omitted_type_column_defaults_to_in_use(self):
        stream = xref_stream([0, 2, 1], [(0, 123, 4)], index=[8, 1], size=9)

        xref = XRef.from_stream(stream)

        self.assertEqual(xref.in_use[8].offset, 123)
        self.assertEqual(xref.in_use[8].generation, 4)

    def test_truncated_final_row_is_ignored(self):
        stream = Stream(
            {'Length': 3, 'W': [1, 2, 1], 'Index': [4, 1], 'Size': 5},
            b'\x01\x00\x10',
        )

        xref = XRef.from_stream(stream)

        self.assertFalse(xref.free)
        self.assertFalse(xref.in_use)
        self.assertFalse(xref.compressed)

    def test_invalid_index_pairs_are_rejected(self):
        stream = xref_stream([1, 2, 1], [(1, 10, 0)], index=[0, 1, 2], size=3)

        with self.assertRaises(ValueError):
            XRef.from_stream(stream)

    def test_invalid_or_empty_row_widths_are_rejected(self):
        invalid = xref_stream([1, 2], [(1, 10)], size=1)
        empty = Stream({'Length': 0, 'W': [0, 0, 0], 'Size': 1}, b'')

        with self.assertRaises(ValueError):
            XRef.from_stream(invalid)
        with self.assertRaises(ValueError):
            XRef.from_stream(empty)

    def test_unknown_entry_type_is_indexed_as_null(self):
        stream = xref_stream([1, 2, 1], [(3, 10, 0)], size=1)

        xref = XRef.from_stream(stream)

        self.assertFalse(xref.free)
        self.assertFalse(xref.in_use)
        self.assertFalse(xref.compressed)
        self.assertTrue(xref.unknown[0].is_unknown)


class XRefLookupTest(unittest.TestCase):
    def test_length_counts_all_entry_types(self):
        xref = XRef.from_stream(xref_stream([1, 2, 1], [(9, 0, 0)], size=1))
        xref.add_entry(XRefEntry(0, 1, 1, TYPE_FREE))
        xref.add_entry(XRefEntry(10, 2, 0, TYPE_IN_USE))
        xref.add_entry(CompressedObjEntry(3, 0, 9))

        self.assertEqual(len(xref), 4)

    def test_newest_revision_wins_even_when_object_was_freed(self):
        newest = XRef()
        newest.add_entry(XRefEntry(0, 7, 1, TYPE_FREE))
        oldest = XRef()
        oldest.add_entry(XRefEntry(10, 7, 0, TYPE_IN_USE))

        index = XRef.build_lookup([newest, oldest])

        self.assertTrue(index[7].is_free)
        self.assertTrue(index[7]._shadows_older_revision)

    def test_live_entry_wins_over_a_free_entry_of_the_same_revision(self):
        xref = XRef()
        xref.add_entry(XRefEntry(0, 7, 1, TYPE_FREE))
        xref.add_entry(XRefEntry(10, 7, 0, TYPE_IN_USE))
        older = XRef()
        older.add_entry(XRefEntry(20, 8, 0, TYPE_IN_USE))

        index = XRef.build_lookup([xref, older])

        self.assertTrue(index[7].is_in_use)
        self.assertEqual(index[7].offset, 10)
        # the duplicate row in one revision does not shadow an older revision
        self.assertFalse(getattr(index[7], "_shadows_older_revision", False))

    def test_compressed_entry_wins_over_a_free_entry_of_the_same_revision(self):
        xref = XRef()
        xref.add_entry(XRefEntry(0, 7, 1, TYPE_FREE))
        xref.add_entry(CompressedObjEntry(7, 0, 9))

        self.assertTrue(XRef.build_lookup([xref])[7].is_compressed)

    def test_compressed_entry_keeps_target_and_object_stream_numbers(self):
        entry = CompressedObjEntry(number=17, index=2, object_stream_number=4)

        self.assertEqual(entry.number, 17)
        self.assertEqual(entry.object_stream_number, 4)
        self.assertEqual(entry.objstm_number, 4)

    def test_merge_copies_each_entry_type_once(self):
        source = XRef()
        source.add_entry(XRefEntry(0, 1, 2, TYPE_FREE))
        source.add_entry(XRefEntry(10, 2, 0, TYPE_IN_USE))
        source.add_entry(CompressedObjEntry(3, 0, 9))
        target = XRef()

        target.merge(source)

        self.assertEqual(list(target.free), [1])
        self.assertEqual(list(target.in_use), [2])
        self.assertEqual(list(target.compressed), [3])

    def test_unknown_newest_entry_shadows_an_older_object(self):
        newest = XRef.from_stream(xref_stream([1, 2, 1], [(9, 0, 0)], size=1))
        oldest = XRef()
        oldest.add_entry(XRefEntry(10, 0, 0, TYPE_IN_USE))

        index = XRef.build_lookup([newest, oldest])

        self.assertTrue(index[0].is_unknown)
        self.assertTrue(index[0]._shadows_older_revision)


class XRefEntryRegressionTest(unittest.TestCase):
    def test_generation_overflow_is_retained_with_warning(self):
        from ..parsers.document import PDFParser

        parser = PDFParser(
            b'xref\n42 1\n0000000010 65536 n\r\ntrailer'
        )
        with self.assertLogs('pdfreader.types.xref', level='WARNING') as logs:
            xref = parser.direct_xref()

        self.assertEqual(xref.in_use[42].generation, 65536)
        self.assertIn('Incorrect generation 65536 for entry 42', logs.output[0])


if __name__ == '__main__':
    unittest.main()
