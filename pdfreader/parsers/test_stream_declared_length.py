"""Streams report what the file declared as /Length next to the effective data length,
and recovering lengths missing from the xref takes a linear number of parser calls."""
import io
import logging
import os
import unittest
from unittest import mock

from ..document import PDFDocument
from ..types import IndirectReference, Stream
from .document import RegistryPDFParser
from .test_stream_length import (
    CONTENT, HEADER_OBJECTS, PAGE, build_pdf, compressed_length_pdf, run_with_timeout, stream_pdf,
)

SAMPLE = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(__file__))),
    "doc", "examples", "pdfs", "encrypted-board-memo.pdf",
)


class QuietTest(unittest.TestCase):

    def setUp(self):
        logging.disable(logging.CRITICAL)
        self.addCleanup(logging.disable, logging.NOTSET)


class DeclaredLengthTest(QuietTest):

    def contents(self, data, fast=True):
        def parse():
            document = PDFDocument(io.BytesIO(data))
            if not fast:
                document.parser._plain_integer_object = lambda num, gen: None
            return next(iter(document.pages())).Contents
        return run_with_timeout(parse, 10)

    def assertLengths(self, stream, declared, dictionary_length, effective=len(CONTENT)):
        self.assertEqual(declared, stream.declared_length)
        self.assertEqual(dictionary_length, stream['Length'])
        self.assertEqual(effective, stream.length)
        self.assertEqual(CONTENT, stream.stream)

    def test_direct_length(self):
        self.assertLengths(self.contents(stream_pdf(b"13")), 13, 13)

    def test_direct_length_that_is_wrong_is_kept_as_declared(self):
        self.assertLengths(self.contents(stream_pdf(b"5")), 5, 5)

    def test_missing_length_is_filled_in(self):
        stream = self.contents(stream_pdf(None))
        self.assertLengths(stream, None, 13)

    def test_indirect_length_by_fast_path(self):
        stream = self.contents(stream_pdf(b"5 0 R", b"13"))
        self.assertLengths(stream, IndirectReference(5, 0), 13)

    def test_indirect_length_by_full_lookup(self):
        stream = self.contents(stream_pdf(b"5 0 R", b"13"), fast=False)
        self.assertLengths(stream, IndirectReference(5, 0), 13)

    def test_indirect_length_in_object_stream(self):
        stream = self.contents(compressed_length_pdf())
        self.assertLengths(stream, IndirectReference(5, 0), 13)

    def test_indirect_length_that_is_wrong_is_kept_as_resolved(self):
        stream = self.contents(stream_pdf(b"5 0 R", b"4"))
        self.assertLengths(stream, IndirectReference(5, 0), 4)

    def test_indirect_length_by_scan_when_missing_from_xref(self):
        data = build_pdf(
            list(HEADER_OBJECTS) + [
                (3, PAGE % b"4 0 R"),
                (4, b"<< /Length 5 0 R >>\nstream\n" + CONTENT + b"\nendstream"),
                (5, b"13"),
            ], unlisted=(5,))
        self.assertLengths(self.contents(data), IndirectReference(5, 0), 13)

    def test_length_object_scanned_after_the_stream_completes_the_dictionary(self):
        # Both objects are only found by scanning, the length one after the stream.
        data = build_pdf(
            list(HEADER_OBJECTS) + [
                (3, PAGE % b"4 0 R"),
                (4, b"<< /Length 6 0 R >>\nstream\n" + CONTENT + b"\nendstream"),
                (5, b"<< /Length 6 0 R >>\nstream\n" + CONTENT + b"\nendstream"),
                (6, b"13"),
            ], unlisted=(4, 5, 6))

        def parse():
            document = PDFDocument(io.BytesIO(data))
            return document.locate_object(5, 0), document.locate_object(4, 0)
        for stream in run_with_timeout(parse, 10):
            self.assertLengths(stream, IndirectReference(6, 0), 13)

    def test_unresolvable_indirect_lengths_keep_the_reference(self):
        for text in (b"9 0 R", b"5 1 R", b"5 0 R"):
            for body in (None, b"<< >>", b"(text)", b"1.5", b"null", b"/Name"):
                stream = self.contents(stream_pdf(text, body))
                self.assertLengths(
                    stream, stream['Length'], stream['Length'])
                self.assertIsInstance(stream['Length'], IndirectReference, (text, body))

    def test_dangling_reference(self):
        stream = self.contents(stream_pdf(b"9 0 R"))
        self.assertLengths(stream, IndirectReference(9, 0), IndirectReference(9, 0))

    def test_unusable_direct_values_are_declared_as_is(self):
        stream = self.contents(stream_pdf(b"1.5"))
        self.assertEqual(13, stream.length)
        self.assertEqual(stream['Length'], stream.declared_length)

    def test_all_resolution_paths_agree(self):
        """Fast path, full lookup and scanning leave the same length facts behind."""
        fast = self.contents(stream_pdf(b"5 0 R", b"13"))
        slow = self.contents(stream_pdf(b"5 0 R", b"13"), fast=False)
        for stream in (fast, slow):
            self.assertEqual(
                (IndirectReference(5, 0), 13, 13), (stream.declared_length, stream['Length'], stream.length))
        self.assertEqual(fast, slow)

    def test_encrypted_stream_reports_declared_and_decrypted_lengths(self):
        with open(SAMPLE, "rb") as handle:
            document = PDFDocument(handle, password="qwerty")
            stream = next(iter(document.pages())).Contents
            if isinstance(stream, list):
                stream = stream[0]
            self.assertIsInstance(stream.declared_length, IndirectReference)
            self.assertEqual(len(stream.stream), stream.length)
            self.assertEqual(stream.length, stream['Length'])

    def test_wrapper_and_from_stream_keep_the_declared_length(self):
        stream = self.contents(stream_pdf(b"5 0 R", b"13"))
        self.assertEqual(IndirectReference(5, 0), stream.declared_length)  # StreamBasedObject
        again = Stream.from_stream(stream)
        self.assertEqual(IndirectReference(5, 0), again.declared_length)
        self.assertEqual(13, again.length)

    def test_stream_constructed_directly(self):
        self.assertEqual(3, Stream({'Length': 3}, b'abc').declared_length)
        self.assertEqual(4, Stream({'Length': 3}, b'abcd').length)
        self.assertIsNone(Stream({'Length': 3}, b'abc', None).declared_length)
        self.assertEqual(3, Stream({'Length': 3}, b'abc').Length)  # attribute access still goes to the dictionary


class StreamReprTest(QuietTest):

    def test_repr_is_unchanged_for_integer_lengths(self):
        self.assertEqual("<Stream:len=3,data=b'abc'>", repr(Stream({'Length': 3}, b'abc')))
        self.assertEqual("<Stream:len=2,data=b'abc'>", repr(Stream({'Length': 2}, b'abc')))

    def test_repr_of_unresolved_reference_shows_the_data_length(self):
        stream = Stream({'Length': IndirectReference(9, 0)}, b'abc')
        self.assertEqual("<Stream:len=3,data=b'abc'>", repr(stream))


class CallCountTest(QuietTest):
    """Recovery of lengths that cannot be resolved takes a linear number of calls."""

    SIZES = (50, 200, 800)

    def shape(self, name, count):
        objects = list(HEADER_OBJECTS) + [(3, PAGE % b"4 0 R")]
        first = 10
        if name == "after":
            objects.append((4, b"<< >>"))
            for i in range(count):
                objects.append((first + i, b"<< /Length %d 0 R >>\nstream\n" % (first + count + i)
                                + CONTENT + b"\nendstream"))
            for i in range(count):
                objects.append((first + count + i, b"13"))
            return (build_pdf(objects, unlisted=tuple(range(first, first + 2 * count))),
                    [first + i for i in range(count)])
        refs = {
            "dangling": lambda i: b"%d 0 R" % (900 + i),
            "wrong generation": lambda i: b"%d 1 R" % (5 + i),
            "next stream": lambda i: b"%d 0 R" % (5 + i),
        }[name]
        for i in range(count + 1):
            objects.append((4 + i, b"<< /Length " + refs(i) + b" >>\nstream\n" + CONTENT + b"\nendstream"))
        unlisted = tuple(range(4, 5 + count)) if name != "dangling" or count % 2 else ()
        return build_pdf(objects, unlisted=unlisted), [4 + i for i in range(count + 1)]

    def count_calls(self, data, nums):
        calls = {'stream': 0, 'scan': 0}
        stream_orig = RegistryPDFParser._stream
        scan_orig = RegistryPDFParser.next_brute_force_object

        def stream(parser, d):
            calls['stream'] += 1
            return stream_orig(parser, d)

        def scan(parser):
            calls['scan'] += 1
            return scan_orig(parser)

        def parse():
            with mock.patch.object(RegistryPDFParser, '_stream', stream), \
                    mock.patch.object(RegistryPDFParser, 'next_brute_force_object', scan):
                document = PDFDocument(io.BytesIO(data))
                try:
                    next(iter(document.pages())).Contents
                except Exception:
                    pass
                return [document.locate_object(num, 0) for num in nums]
        found = run_with_timeout(parse, 60)
        return calls, found

    def check(self, name, scans_bound):
        for count in self.SIZES:
            data, nums = self.shape(name, count)
            calls, found = self.count_calls(data, nums)
            self.assertEqual([CONTENT] * len(nums), [s.stream for s in found], (name, count))
            # about three parses per stream (scan, deferred retry, direct lookup)
            self.assertLessEqual(calls['stream'], 4 * count + 20, (name, count, calls))
            self.assertLessEqual(calls['scan'], scans_bound(count), (name, count, calls))

    def test_dangling_references(self):
        self.check("dangling", lambda count: 8)

    def test_wrong_generation_references(self):
        self.check("wrong generation", lambda count: 8)

    def test_references_to_the_next_stream(self):
        self.check("next stream", lambda count: count + 20)

    def test_length_objects_after_the_streams(self):
        self.check("after", lambda count: 8)
        for count in self.SIZES:
            data, nums = self.shape("after", count)
            _, found = self.count_calls(data, nums)
            # the length objects were reached by the scan, so the dictionary shows them
            self.assertEqual(13, found[0]['Length'])


if __name__ == '__main__':
    unittest.main()
