import unittest
from pathlib import Path

from ..exceptions import ParserException
from ..registry import Registry
from ..safety import RecoveryReport
from ..types import (
    Array,
    CompressedObjEntry,
    Dictionary,
    IndirectObject,
    String,
    XRefEntry,
    null,
)
from ..types.xref import BaseXrefEntry, TYPE_FREE, TYPE_IN_USE
from .document import PDFParser, RegistryPDFParser


class DirectXRefTest(unittest.TestCase):
    def test_bulk_entries_are_streamed_after_validation(self):
        parser = PDFParser(b'0000000017 00000 n\r\n')

        entries = parser.xref_entries(1)

        self.assertIs(iter(entries), entries)
        self.assertEqual(list(entries), [(17, 0, TYPE_IN_USE)])

    def test_bulk_entries_are_read_in_bounded_batches(self):
        row = b'0000000017 00000 n\r\n'
        count = PDFParser.xref_batch_size + 1
        parser = PDFParser(row * count)
        read_sizes = []
        read = parser.read

        def tracked_read(size):
            read_sizes.append(size)
            return read(size)

        parser.read = tracked_read

        self.assertEqual(len(list(parser.xref_entries(count))), count)
        self.assertEqual(
            read_sizes,
            [PDFParser.xref_batch_size * 20, 20],
        )

    def test_later_nonstandard_batch_uses_compatible_fallback(self):
        parser = PDFParser(
            b'0000000017 00000 n\r\n'
            b'0000000018 00000 n\r\n'
            b'0000000019 00000 n\n'
        )
        parser.xref_batch_size = 2

        self.assertEqual(
            list(parser.xref_entries(3)),
            [
                (17, 0, TYPE_IN_USE),
                (18, 0, TYPE_IN_USE),
                (19, 0, 'n'),
            ],
        )

    def test_fixed_width_entries_are_parsed_in_bulk(self):
        parser = PDFParser(
            b'xref\r\n'
            b'0 2\r\n'
            b'0000000000 65535 f\r\n'
            b'0000000017 00000 n\r\n'
            b'5 1\r\n'
            b'0000000099 00002 n\r\n'
            b'trailer'
        )

        xref = parser.direct_xref()

        self.assertEqual(xref.free[0].generation, 65535)
        self.assertEqual(xref.in_use[1].offset, 17)
        self.assertEqual(xref.in_use[5].generation, 2)
        self.assertEqual(parser.read(7), b'trailer')

    def test_nonstandard_lf_entries_use_compatible_fallback(self):
        parser = PDFParser(
            b'xref\n'
            b'3 2\n'
            b'0000000042 00000 n\n'
            b'0000000000 00001 f\n'
            b'trailer'
        )

        xref = parser.direct_xref()

        self.assertEqual(xref.in_use[3].offset, 42)
        self.assertEqual(xref.free[4].generation, 1)
        self.assertEqual(parser.read(7), b'trailer')

    def test_fixed_width_entries_without_line_endings_remain_supported(self):
        parser = PDFParser(
            b'xref\n'
            b'0 2\n'
            b'0000000000 65535 f  '
            b'0000000017 00000 n  '
            b'trailer'
        )

        xref = parser.direct_xref()

        self.assertEqual(xref.free[0].generation, 65535)
        self.assertEqual(xref.in_use[1].offset, 17)
        self.assertEqual(parser.read(7), b'trailer')

    def test_fixed_width_entries_accept_mixed_whitespace_suffixes(self):
        parser = PDFParser(
            b'xref\n'
            b'0 2\n'
            b'0000000000 65535 f  '
            b'0000000017 00000 n\t\n'
            b'trailer'
        )

        xref = parser.direct_xref()

        self.assertEqual(xref.free[0].generation, 65535)
        self.assertEqual(xref.in_use[1].offset, 17)
        self.assertEqual(parser.read(7), b'trailer')

    def test_malformed_entry_still_raises_parser_exception(self):
        parser = PDFParser(b'xref\n0 1\ninvalid entry\ntrailer')

        with self.assertRaises(ParserException):
            parser.direct_xref()

    def test_negative_fixed_width_fields_use_malformed_fallback(self):
        parser = PDFParser(b'xref\n0 1\n-000000001 00000 n\r\ntrailer')

        with self.assertRaises(ParserException):
            parser.direct_xref()

    def test_impossible_entry_count_is_rejected_before_bulk_read(self):
        parser = PDFParser(b'xref\n0 1000000000\ntrailer')

        with self.assertRaises(ParserException):
            parser.direct_xref()

    def test_fallback_rejects_an_unbounded_row(self):
        parser = PDFParser(b'xref\n0 1\n' + b'0' * 65 + b'\ntrailer')

        with self.assertRaises(ParserException):
            parser.direct_xref()


class XRefStreamPredictorTest(unittest.TestCase):
    def test_png_up_rows_decode_before_xref_type_dispatch(self):
        fixture = (
            Path(__file__).parents[2]
            / 'doc'
            / 'examples'
            / 'pdfs'
            / 'library-annual-report.pdf'
        )

        self.assertIn(b'/Predictor 12', fixture.read_bytes())
        with fixture.open('rb') as source:
            xref = PDFParser(source).pdf_trailer().xrefs[0]

        self.assertIn(54, xref.free)
        self.assertIn(5, xref.compressed)
        self.assertIn(4, xref.in_use)
        self.assertFalse(xref.unknown)


class XRefObjectLookupTest(unittest.TestCase):
    def parser_for(self, entry):
        parser = RegistryPDFParser.__new__(RegistryPDFParser)
        parser.registry = Registry()
        parser.xref_index = {} if entry is None else {entry.number: entry}
        parser.xref_lookup_stack = set()
        parser.recovery = RecoveryReport()
        return parser

    def test_missing_and_free_entries_do_not_read_file(self):
        entries = (None, XRefEntry(0, 8, 1, TYPE_FREE))
        for entry in entries:
            parser = self.parser_for(entry)
            parser.reset = lambda offset: self.fail('unexpected file read')

            self.assertIsNone(parser.locate_object_by_xref(8, 0))

    def test_in_use_entry_is_read_once(self):
        entry = XRefEntry(42, 8, 0, TYPE_IN_USE)
        parser = self.parser_for(entry)
        offsets = []
        parser.reset = offsets.append
        parser.indirect_object = lambda: parser.registry.register(IndirectObject(8, 0, 123))

        value = parser.locate_object_by_xref(8, 0)

        self.assertEqual(value, 123)
        self.assertEqual(offsets, [42])

    def test_registered_falsey_values_skip_fallback_lookup(self):
        values = (null, False, 0, String(), Array(), Dictionary())
        for value in values:
            with self.subTest(value=value):
                entry = XRefEntry(42, 8, 0, TYPE_IN_USE)
                parser = self.parser_for(entry)
                parser.registry.register(IndirectObject(8, 0, value))
                parser.reset = lambda offset: self.fail(
                    'unexpected xref lookup'
                )
                parser.next_brute_force_object = lambda: self.fail(
                    'unexpected brute-force lookup'
                )
                parser.brute_force_lookup_stack = []

                self.assertIs(parser.locate_object(8, 0), value)

    @staticmethod
    def registering(parser, value):
        def lookup(num, gen):
            parser.registry.register(IndirectObject(num, gen, value))
            return value
        return lookup

    def test_falsey_value_registered_by_xref_lookup_skips_later_lookups(self):
        for value in (null, False, 0, String(), Array(), Dictionary()):
            with self.subTest(value=value):
                parser = self.parser_for(None)
                parser.locate_object_by_xref = self.registering(parser, value)
                parser.locate_object_by_registry_offset = (
                    lambda num, gen: self.fail('unexpected offset lookup')
                )
                parser.next_brute_force_object = lambda: self.fail(
                    'unexpected brute-force lookup'
                )
                parser.brute_force_lookup_stack = []

                self.assertIs(parser.locate_object(8, 0), value)

    def test_falsey_value_registered_by_offset_lookup_skips_brute_force(self):
        for value in (null, False, 0, String(), Array(), Dictionary()):
            with self.subTest(value=value):
                parser = self.parser_for(None)
                parser.locate_object_by_xref = lambda num, gen: None
                parser.locate_object_by_registry_offset = self.registering(
                    parser, value)
                parser.next_brute_force_object = lambda: self.fail(
                    'unexpected brute-force lookup'
                )
                parser.brute_force_lookup_stack = []

                self.assertIs(parser.locate_object(8, 0), value)

    def test_malformed_in_use_entry_falls_back_without_result(self):
        entry = XRefEntry(42, 8, 0, TYPE_IN_USE)
        parser = self.parser_for(entry)
        parser.reset = lambda offset: None

        def fail_to_parse():
            raise ParserException('broken object')

        parser.indirect_object = fail_to_parse

        self.assertIsNone(parser.locate_object_by_xref(8, 0))

    def test_compressed_entry_loads_its_object_stream(self):
        entry = CompressedObjEntry(number=8, index=2, object_stream_number=4)
        parser = self.parser_for(entry)
        lookups = []

        def locate_object(number, generation):
            lookups.append((number, generation))
            parser.registry.register(IndirectObject(8, 0, 456))

        parser.locate_object = locate_object

        value = parser.locate_object_by_xref(8, 0)

        self.assertEqual(value, 456)
        self.assertEqual(lookups, [(4, 0)])

    def test_compressed_entry_uses_its_object_stream_generation(self):
        entry = CompressedObjEntry(number=8, index=2, object_stream_number=4)
        parser = self.parser_for(entry)
        parser.xref_index[4] = XRefEntry(42, 4, 3, TYPE_IN_USE)
        lookups = []

        def locate_object(number, generation):
            lookups.append((number, generation))
            parser.registry.register(IndirectObject(8, 0, 456))

        parser.locate_object = locate_object

        value = parser.locate_object_by_xref(8, 0)

        self.assertEqual(value, 456)
        self.assertEqual(lookups, [(4, 3)])

    def test_free_entry_prevents_recovering_an_older_object(self):
        entry = XRefEntry(0, 8, 1, TYPE_FREE)
        entry._shadows_older_revision = True
        parser = self.parser_for(entry)
        parser.registry.register(IndirectObject(8, 0, 123))
        parser.next_brute_force_object = lambda: self.fail(
            'unexpected brute-force lookup'
        )

        self.assertIs(parser.locate_object(8, 0), null)

    def test_unknown_entry_prevents_brute_force_recovery(self):
        entry = BaseXrefEntry(8, typ=3)
        parser = self.parser_for(entry)
        parser.registry.register(IndirectObject(8, 0, 123))
        parser.next_brute_force_object = lambda: self.fail(
            'unexpected brute-force lookup'
        )

        self.assertIs(parser.locate_object(8, 0), null)

    def test_compressed_object_cycle_does_not_recurse(self):
        parser = self.parser_for(CompressedObjEntry(8, 0, 4))
        parser.xref_index[4] = CompressedObjEntry(4, 0, 8)
        parser.brute_force_lookup_stack = []

        def not_found():
            raise ParserException('not found')

        parser.next_brute_force_object = not_found

        self.assertIsNone(parser.locate_object(8, 0))
        self.assertFalse(parser.xref_lookup_stack)

    def test_missing_entry_retains_brute_force_recovery(self):
        parser = self.parser_for(None)
        parser.brute_force_lookup_stack = []
        parser.next_brute_force_object = lambda: parser.registry.register(
            IndirectObject(8, 0, 789)
        )

        self.assertEqual(parser.locate_object(8, 0), 789)

    def test_evicted_brute_force_object_reloads_from_recorded_offset(self):
        parser = self.parser_for(None)
        parser.registry = Registry(cache_size=1)
        parser.registry.register(
            IndirectObject(8, 0, 123), b_offset=42, e_offset=55
        )
        parser.registry.register(IndirectObject(9, 0, 456))
        parser.brute_force_lookup_stack = []
        parser.next_brute_force_object = lambda: self.fail(
            'unexpected brute-force lookup'
        )
        states = []
        parser.get_state = lambda: 'saved-state'
        parser.set_state = states.append
        offsets = []
        parser.reset = offsets.append
        parser.indirect_object = lambda: parser.registry.register(
            IndirectObject(8, 0, 123), b_offset=42, e_offset=55
        )

        self.assertEqual(123, parser.locate_object(8, 0))
        self.assertEqual([42], offsets)
        self.assertEqual(['saved-state'], states)

if __name__ == '__main__':
    unittest.main()
