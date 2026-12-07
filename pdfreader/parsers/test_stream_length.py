"""/Length is a hint: unusable values must fall back to scanning for ``endstream``."""
import io
import logging
import os
import tempfile
import threading
import time
import unittest
from unittest import mock

from ..buffer import Buffer
from ..cache import CacheLimits
from ..document import PDFDocument
from ..exceptions import PDFException
from .base import BasicTypesParser
from .document import RegistryPDFParser

CONTENT = b"BT (hi) Tj ET"
HEADER_OBJECTS = (
    (1, b"<< /Type /Catalog /Pages 2 0 R >>"),
    (2, b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>"),
)
PAGE = b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 100 100] /Contents %s /Resources << >> >>"


def build_pdf(objects, unlisted=()):
    """Builds a classic-xref PDF; objects in ``unlisted`` are free in the xref."""
    out = bytearray(b"%PDF-1.4\n")
    offsets = {}
    for num, body in objects:
        offsets[num] = len(out)
        out += b"%d 0 obj\n" % num + body + b"\nendobj\n"
    size = max(num for num, _ in objects) + 1
    start = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % size
    for num in range(1, size):
        if num in offsets and num not in unlisted:
            out += b"%010d 00000 n \n" % offsets[num]
        else:
            out += b"0000000000 00000 f \n"
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (size, start)
    return bytes(out)


def stream_pdf(length, length_object=None, content=CONTENT, extra=()):
    """PDF with one content stream (object 4) whose dictionary holds ``length``."""
    dictionary = b"<< /Length " + length + b" >>" if length is not None else b"<< >>"
    objects = list(HEADER_OBJECTS) + [
        (3, PAGE % b"4 0 R"),
        (4, dictionary + b"\nstream\n" + content + b"\nendstream"),
    ]
    if length_object is not None:
        objects.append((5, length_object))
    objects.extend(extra)
    return build_pdf(objects)


# Hang backstop only: parsing these inputs takes well under a second, so this is
# hundreds of times the normal duration and stays safe on slow, coverage-traced
# CI runners.  The tests assert results and call counts, never speed.
HANG_TIMEOUT = 120


def run_with_timeout(func, timeout=HANG_TIMEOUT):
    """Runs ``func`` in a daemon thread so a hang fails the test instead of CI."""
    result = {}

    def target():
        try:
            result['value'] = func()
        except BaseException as exc:  # reported to the test thread
            result['error'] = exc

    thread = threading.Thread(target=target)
    thread.daemon = True
    thread.start()
    thread.join(timeout)
    if thread.is_alive():
        raise AssertionError("stream length handling did not finish in {} s".format(timeout))
    if 'error' in result:
        raise result['error']
    return result['value']


class StreamLengthHintTest(unittest.TestCase):

    def setUp(self):
        logging.disable(logging.CRITICAL)
        self.addCleanup(logging.disable, logging.NOTSET)

    def contents(self, data, timeout=HANG_TIMEOUT):
        def parse():
            document = PDFDocument(io.BytesIO(data))
            return next(iter(document.pages())).Contents
        return run_with_timeout(parse, timeout)

    def assertRecovered(self, data, timeout=HANG_TIMEOUT):
        stream = self.contents(data, timeout)
        self.assertEqual(CONTENT, stream.stream)
        return stream

    def test_valid_indirect_length_is_kept(self):
        stream = self.assertRecovered(stream_pdf(b"5 0 R", b"13"))
        self.assertEqual(13, stream['Length'])

    def test_valid_direct_length_is_kept(self):
        stream = self.assertRecovered(stream_pdf(b"13"))
        self.assertEqual(13, stream['Length'])

    def test_endstream_text_inside_data_with_correct_length(self):
        content = b"ab\nendstream\ncd"
        for length, length_object in ((b"15", None), (b"5 0 R", b"15")):
            stream = self.contents(stream_pdf(length, length_object, content))
            self.assertEqual(content, stream.stream)
            self.assertEqual(15, stream['Length'])

    def test_length_too_large(self):
        self.assertRecovered(stream_pdf(b"5 0 R", b"9999"))

    def test_dangling_reference(self):
        self.assertRecovered(stream_pdf(b"9 0 R"))

    def test_null_length(self):
        self.assertRecovered(stream_pdf(b"5 0 R", b"null"))

    def test_name_length(self):
        self.assertRecovered(stream_pdf(b"5 0 R", b"/Foo"))

    def test_string_length(self):
        self.assertRecovered(stream_pdf(b"5 0 R", b"(13)"))

    def test_stream_as_length(self):
        self.assertRecovered(stream_pdf(b"5 0 R", b"<< /Length 2 >>\nstream\nab\nendstream"))

    def test_reference_chain(self):
        self.assertRecovered(stream_pdf(b"5 0 R", b"6 0 R", extra=[(6, b"13")]))

    def test_self_reference(self):
        self.assertRecovered(stream_pdf(b"5 0 R", b"5 0 R"))

    def test_two_object_cycle(self):
        self.assertRecovered(stream_pdf(b"5 0 R", b"6 0 R", extra=[(6, b"5 0 R")]))

    def test_real_length(self):
        self.assertRecovered(stream_pdf(b"13.0"))
        self.assertRecovered(stream_pdf(b"5 0 R", b"13.0"))

    def test_negative_length(self):
        self.assertRecovered(stream_pdf(b"-5"))
        self.assertRecovered(stream_pdf(b"5 0 R", b"-5"))

    def test_boolean_length_is_not_an_integer(self):
        self.assertRecovered(stream_pdf(b"true"))

    def test_missing_length_returns_the_stream(self):
        stream = self.assertRecovered(stream_pdf(None))
        self.assertEqual(len(CONTENT), stream['Length'])

    def test_wrong_generation_does_not_hang(self):
        self.assertRecovered(stream_pdf(b"5 1 R", b"13"))

    def test_huge_direct_length_does_not_hang(self):
        self.assertRecovered(stream_pdf(b"1000000000000000"))

    def test_huge_indirect_length_does_not_hang(self):
        self.assertRecovered(stream_pdf(b"5 0 R", b"1000000000000000"))

    def test_length_object_missing_from_xref_is_still_found(self):
        data = build_pdf(
            list(HEADER_OBJECTS) + [
                (3, PAGE % b"4 0 R"),
                (4, b"<< /Length 5 0 R >>\nstream\n" + CONTENT + b"\nendstream"),
                (5, b"13"),
            ],
            unlisted=(5,))
        stream = self.assertRecovered(data)
        self.assertEqual(13, stream['Length'])

    def test_many_streams_with_lengths_missing_from_xref(self):
        count = 60
        first = 10
        contents = b"[" + b" ".join(b"%d 0 R" % (first + i) for i in range(count)) + b"]"
        objects = list(HEADER_OBJECTS) + [(3, PAGE % contents)]
        for i in range(count):
            objects.append((
                first + i,
                b"<< /Length %d 0 R >>\nstream\n" % (first + count + i) + CONTENT + b"\nendstream"))
        for i in range(count):
            objects.append((first + count + i, b"13"))
        data = build_pdf(objects, unlisted=tuple(first + count + i for i in range(count)))

        streams = self.contents(data, timeout=HANG_TIMEOUT)

        self.assertEqual([CONTENT] * count, [s.stream for s in streams])

    def streams_pdf(self, count, length_for, unlisted_xref=False):
        """Page with a content stream (4) and ``count`` more; ``length_for(i)`` is the /Length text."""
        objects = list(HEADER_OBJECTS) + [(3, PAGE % b"4 0 R")]
        for i in range(count + 1):
            objects.append((
                4 + i,
                b"<< /Length " + length_for(i) + b" >>\nstream\n" + CONTENT + b"\nendstream"))
        unlisted = tuple(range(4, 4 + count + 1)) if unlisted_xref else ()
        return build_pdf(objects, unlisted=unlisted)

    def assertAllStreamsRecovered(self, data, count, timeout=HANG_TIMEOUT):
        def parse_all():
            document = PDFDocument(io.BytesIO(data))
            found = [next(iter(document.pages())).Contents.stream]
            found += [document.locate_object(4 + i, 0).stream for i in range(count + 1)]
            return found
        started = time.time()
        found = run_with_timeout(parse_all, timeout)
        self.assertEqual([CONTENT] * (count + 2), found)
        return time.time() - started

    def test_dangling_lengths_take_linear_time(self):
        for unlisted_xref in (False, True):
            for count in (40, 300):
                data = self.streams_pdf(
                    count, lambda i: b"%d 0 R" % (900 + i), unlisted_xref)
                self.assertAllStreamsRecovered(data, count)

    def test_wrong_generation_lengths_pointing_at_the_next_stream(self):
        for count in (40, 300):
            data = self.streams_pdf(
                count, lambda i: b"%d 1 R" % (5 + i), unlisted_xref=True)
            self.assertAllStreamsRecovered(data, count)

    def test_correct_generation_lengths_pointing_at_the_next_stream(self):
        for count in (40, 300):
            data = self.streams_pdf(
                count, lambda i: b"%d 0 R" % (5 + i), unlisted_xref=True)
            self.assertAllStreamsRecovered(data, count)

    def test_length_objects_after_the_streams_are_still_found_by_scanning(self):
        count = 50
        first = 10
        objects = list(HEADER_OBJECTS) + [(3, PAGE % b"4 0 R"), (4, b"<< >>")]
        for i in range(count):
            objects.append((
                first + i,
                b"<< /Length %d 0 R >>\nstream\n" % (first + count + i) + CONTENT + b"\nendstream"))
        for i in range(count):
            objects.append((first + count + i, b"13"))
        data = build_pdf(
            objects, unlisted=tuple(range(first, first + 2 * count)))

        def parse_all():
            document = PDFDocument(io.BytesIO(data))
            return [document.locate_object(first + i, 0) for i in range(count)]

        for stream in run_with_timeout(parse_all):
            self.assertEqual(CONTENT, stream.stream)

    def test_length_chain_through_listed_streams_back_to_the_scanned_object_terminates(self):
        # 4 -> 5 (listed stream) -> 7 (listed stream) -> 8, and 8 is the object
        # the brute-force scan is looking for (not listed on the xref).
        objects = list(HEADER_OBJECTS) + [
            (3, PAGE % b"8 0 R"),
            (4, b"<< /Length 5 0 R >>\nstream\nabc\nendstream"),
            (6, b"<< /Length 4 >>\nstream\nabcd\nendstream"),
            (5, b"<< /Length 7 0 R >>\nstream\nabc\nendstream"),
            (7, b"<< /Length 8 0 R >>\nstream\nabc\nendstream"),
            (8, b"<< /Length 8 0 R >>\nstream\nx\nendstream"),
        ]
        data = build_pdf(objects, unlisted=(8,))

        stream = self.contents(data)

        self.assertEqual(b"x", stream.stream)

    def test_length_object_after_other_objects_resolves_exactly(self):
        payloads = (CONTENT + b"\n", b"abc\nendstream\ndef\n", b"x\r\n\r\n")
        for gap in (0, 1, 2, 4, 30):
            for payload in payloads:
                objects = list(HEADER_OBJECTS) + [
                    (3, PAGE % b"4 0 R"),
                    (4, b"<< /Length 100 0 R >>\nstream\n" + payload + b"\nendstream"),
                ]
                objects += [(10 + i, b"<< /Filler %d >>" % i) for i in range(gap)]
                objects.append((100, b"%d" % len(payload)))
                data = build_pdf(objects, unlisted=(100,))

                stream = self.contents(data)

                self.assertEqual(payload, stream.stream, (gap, payload))
                self.assertEqual(len(payload), stream['Length'], (gap, payload))

    def test_recursion_error_while_resolving_length_degrades_to_scan(self):
        parser = RegistryPDFParser.__new__(RegistryPDFParser)
        parser.buffer = Buffer(b"stream\n" + CONTENT + b"\nendstream", 0, 8)
        parser._skip_length_lookup = False

        def explode(num, gen):
            raise RecursionError()
        parser.locate_object = explode
        from ..types import IndirectReference

        stream = parser._stream({'Length': IndirectReference(5, 0)})

        self.assertEqual(CONTENT, stream.stream)

    def test_stream_without_endstream_keeps_the_declared_length(self):
        parser = BasicTypesParser(b"stream\nabc without end")

        with mock.patch('pdfreader.parsers.base.log') as log:
            stream = parser._stream({'Length': 3})

        self.assertEqual(b"abc", stream.stream)
        self.assertTrue(log.warning.called)

    def test_stream_without_endstream_or_length_ends_at_endobj_or_input(self):
        with mock.patch('pdfreader.parsers.base.log'):
            at_endobj = BasicTypesParser(b"stream\nabc\nendobj\n")._stream({})
        with mock.patch('pdfreader.parsers.base.log'):
            at_end = BasicTypesParser(b"stream\r\nabc\r\n")._stream({})

        self.assertEqual(b"abc", at_endobj.stream)
        self.assertEqual(b"abc", at_end.stream)

    def test_declared_length_beyond_endobj_does_not_swallow_the_next_objects(self):
        source = b"stream\nabc\nendobj\n5 0 obj<<>>endobj\n"
        with mock.patch('pdfreader.parsers.base.log'):
            stream = BasicTypesParser(source, 0)._stream({'Length': 30})

        self.assertEqual(b"abc", stream.stream)

    def test_unrecoverable_stream_raises_a_pdf_exception(self):
        class NoSize(io.BytesIO):
            def seek(self, offset, whence=0):
                if whence == 2 and offset == 0:
                    raise OSError("size unknown")
                return super(NoSize, self).seek(offset, whence)

        parser = BasicTypesParser(Buffer(NoSize(b"stream\nabc without end"), 0, 8))

        with self.assertRaises(PDFException) as ctx:
            parser._stream({})
        self.assertTrue(ctx.exception.recovery_action)

    def test_unknown_input_size_still_validates_with_a_guarded_read(self):
        class NoSize(io.BytesIO):
            def seek(self, offset, whence=0):
                if whence == 2 and offset == 0:
                    raise OSError("size unknown")
                return super(NoSize, self).seek(offset, whence)

        parser = BasicTypesParser(Buffer(NoSize(b"stream\n" + CONTENT + b"\nendstream"), 0, 8))
        self.assertIsNone(parser.buffer.remaining_bytes())

        stream = parser._stream({'Length': 10 ** 9})

        self.assertEqual(CONTENT, stream.stream)
        self.assertEqual(1, parser.boundary_scan_stats['endstream_fallbacks'])

    def test_fallback_is_counted_for_unusable_lengths(self):
        for length in ({'Length': 'x'}, {}, {'Length': 10 ** 15}):
            parser = BasicTypesParser(b"stream\n" + CONTENT + b"\nendstream")
            stream = parser._stream(dict(length))
            self.assertEqual(CONTENT, stream.stream)
            self.assertEqual(1, parser.boundary_scan_stats['endstream_fallbacks'])

    def test_valid_length_does_not_scan(self):
        parser = BasicTypesParser(b"stream\n" + CONTENT + b"\nendstream")
        parser._stream({'Length': len(CONTENT)})
        self.assertNotIn('endstream_fallbacks', parser.boundary_scan_stats)


def incremental_update(data, objects):
    """Appends a classic-xref revision redefining ``objects`` (num -> body) to ``data``."""
    out = bytearray(data)
    prev = int(data[data.rindex(b"startxref") + 9:].split()[0])
    offsets = {}
    for num, body in sorted(objects.items()):
        offsets[num] = len(out)
        out += b"%d 0 obj\n" % num + body + b"\nendobj\n"
    start = len(out)
    out += b"xref\n"
    for num in sorted(offsets):
        out += b"%d 1\n%010d 00000 n \n" % (num, offsets[num])
    out += b"trailer\n<< /Size 20 /Root 1 0 R /Prev %d >>\nstartxref\n%d\n%%%%EOF\n" % (prev, start)
    return bytes(out)


def compressed_length_pdf(value=b"13"):
    """xref-stream PDF whose stream length object (5) lives in object stream 6."""
    objects = [
        (1, b"<< /Type /Catalog /Pages 2 0 R >>"),
        (2, b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>"),
        (3, PAGE % b"4 0 R"),
        (4, b"<< /Length 5 0 R >>\nstream\n" + CONTENT + b"\nendstream"),
    ]
    out = bytearray(b"%PDF-1.5\n")
    offsets = {}
    for num, body in objects:
        offsets[num] = len(out)
        out += b"%d 0 obj\n" % num + body + b"\nendobj\n"
    header = b"5 0 "
    packed = header + value + b" "
    offsets[6] = len(out)
    out += (b"6 0 obj\n<< /Type /ObjStm /N 1 /First %d /Length %d >>\nstream\n" % (len(header), len(packed))
            + packed + b"\nendstream\nendobj\n")
    offsets[7] = len(out)
    rows = b"\x00" + (0).to_bytes(4, "big") + (65535).to_bytes(2, "big")
    for num in range(1, 8):
        if num == 5:
            rows += b"\x02" + (6).to_bytes(4, "big") + (0).to_bytes(2, "big")
        else:
            rows += b"\x01" + offsets[num].to_bytes(4, "big") + (0).to_bytes(2, "big")
    out += (b"7 0 obj\n<< /Type /XRef /Size 8 /W [1 4 2] /Root 1 0 R /Length %d >>\nstream\n" % len(rows)
            + rows + b"\nendstream\nendobj\nstartxref\n%d\n%%%%EOF\n" % offsets[7])
    return bytes(out)


class IntegerLengthFastPathTest(unittest.TestCase):
    """``/Length n g R`` naming a plain integer is read without the full object parser."""

    def setUp(self):
        logging.disable(logging.CRITICAL)
        self.addCleanup(logging.disable, logging.NOTSET)

    def open(self, data):
        return PDFDocument(io.BytesIO(data))

    def contents(self, data, fast=True, timeout=HANG_TIMEOUT):
        """Returns (stream, parser stats); ``fast=False`` disables the fast path."""
        def parse():
            document = self.open(data)
            if not fast:
                document.parser._plain_integer_object = lambda num, gen: None
            stream = next(iter(document.pages())).Contents
            if isinstance(stream, list):
                stream = list(stream)  # resolves every stream before the statistics are read
            return stream, document.parser.boundary_scan_stats, document
        return run_with_timeout(parse, timeout)

    def assertSameWithAndWithoutFastPath(self, data):
        fast, fast_stats, _ = self.contents(data, fast=True)
        slow, slow_stats, _ = self.contents(data, fast=False)
        self.assertEqual(slow.stream, fast.stream)
        self.assertEqual(slow['Length'], fast['Length'])
        self.assertEqual(CONTENT, fast.stream)
        return fast_stats, slow_stats

    def test_simple_case_uses_fast_path_and_not_the_full_lookup(self):
        data = stream_pdf(b"5 0 R", b"13")
        document = self.open(data)
        parser = document.parser
        parser.reset(data.index(b"4 0 obj"))
        with mock.patch.object(parser, 'locate_object', side_effect=AssertionError('slow path')), \
                mock.patch.object(parser, 'locate_object_by_xref', side_effect=AssertionError('slow path')), \
                mock.patch.object(parser, 'indirect_object', wraps=parser.indirect_object) as full_parser:
            stream = parser.indirect_object()
        # only the outer stream object went through the full parser
        self.assertEqual(1, full_parser.call_count)
        self.assertEqual(CONTENT, stream.val.stream)
        self.assertEqual(13, stream.val['Length'])
        stats = document.parser.boundary_scan_stats
        self.assertEqual(1, stats.get('length_fast_path'))
        self.assertNotIn('length_full_lookup', stats)

    def test_fast_path_registers_the_integer_and_keeps_position(self):
        data = stream_pdf(b"5 0 R", b"13")
        document = self.open(data)
        parser = document.parser
        parser.reset(0)
        before = parser.get_state()
        self.assertEqual(13, parser._plain_integer_object(5, 0))
        self.assertEqual(before, parser.get_state())
        # registered like the full parser does, so a later scan cannot register another copy first
        self.assertTrue(document.registry.is_registered(5, 0))
        self.assertEqual(13, document.registry.get(5, 0))
        self.assertEqual((None, None), document.registry.indirect_object_offsets[5, 0])

    def test_fast_path_records_offsets_like_the_full_parser_when_tracking(self):
        data = stream_pdf(b"5 0 R", b"13")
        recorded = []
        for fast in (True, False):
            document = PDFDocument(io.BytesIO(data), cache_limits=CacheLimits(registry_objects=100))
            if not fast:
                document.parser._plain_integer_object = lambda num, gen: None
            next(iter(document.pages())).Contents
            recorded.append(document.registry.indirect_object_offsets[5, 0])
        self.assertEqual(recorded[1][0], recorded[0][0])
        self.assertEqual(data.index(b"5 0 obj"), recorded[0][0])
        self.assertEqual(recorded[1][1], recorded[0][1])

    def test_many_streams_use_the_fast_path(self):
        count = 30
        first = 10
        contents = b"[" + b" ".join(b"%d 0 R" % (first + i) for i in range(count)) + b"]"
        objects = list(HEADER_OBJECTS) + [(3, PAGE % contents)]
        for i in range(count):
            objects.append((first + i, b"<< /Length %d 0 R >>\nstream\n" % (first + count + i)
                            + CONTENT + b"\nendstream"))
        for i in range(count):
            objects.append((first + count + i, b"13"))
        data = build_pdf(objects)
        streams, stats, document = self.contents(data)
        self.assertEqual([CONTENT] * count, [s.stream for s in streams])
        self.assertEqual(count, stats.get('length_fast_path'))
        self.assertNotIn('length_full_lookup', stats)

    def scan_scenario(self, data, use_mmap=False, fast=True):
        """Parse stream 4, force a brute-force scan with a dangling lookup, parse stream 6."""
        path = None
        fileobj = None
        try:
            if use_mmap:
                handle = tempfile.NamedTemporaryFile(delete=False)
                path = handle.name
                handle.write(data)
                handle.close()
                fileobj = open(path, 'rb')
                document = PDFDocument(fileobj, use_mmap=True)
            else:
                document = self.open(data)
            parser = document.parser
            if not fast:
                parser._plain_integer_object = lambda num, gen: None
            first = parser.locate_object(4, 0)
            parser.locate_object(99, 0)
            second = parser.locate_object(6, 0)
            result = (first['Length'], first.stream, second['Length'], second.stream,
                      parser.registry.get(5, 0))
            document.close()
            return result
        finally:
            if fileobj is not None:
                fileobj.close()
            if path:
                os.remove(path)

    def assertScanScenarioMatches(self, data, expected_length_object):
        for use_mmap in (False, True):
            fast = self.scan_scenario(data, use_mmap, fast=True)
            slow = self.scan_scenario(data, use_mmap, fast=False)
            self.assertEqual(slow, fast)
            self.assertEqual(expected_length_object, fast[4])

    def test_redefined_length_object_survives_a_later_brute_force_scan(self):
        tricky = b"12345\nendstream\nXYZ"
        objects = list(HEADER_OBJECTS) + [
            (3, PAGE % b"4 0 R"),
            (4, b"<< /Length 5 0 R >>\nstream\n" + tricky + b"\nendstream"),
            (5, b"5"),
            (6, b"<< /Length 5 0 R >>\nstream\n" + tricky + b"\nendstream"),
            (7, b"(" + b"x" * 1100 + b")"),  # mmap needs at least a tail window of data
        ]
        data = incremental_update(build_pdf(objects), {5: b"19"})
        self.assertScanScenarioMatches(data, 19)
        result = self.scan_scenario(data)
        self.assertEqual((19, tricky), (result[2], result[3]))

    def test_fake_length_object_inside_stream_data_does_not_win_a_scan(self):
        fake = b"junk\n5 0 obj\n7\nendobj\n"
        data = build_pdf(list(HEADER_OBJECTS) + [
            (3, PAGE % b"4 0 R"),
            (4, b"<< /Length 5 0 R >>\nstream\n" + fake + b"\nendstream"),
            (5, b"%d" % len(fake)),
            (6, b"<< /Length 5 0 R >>\nstream\n" + fake + b"\nendstream"),
            (7, b"(" + b"x" * 1100 + b")"),
        ])
        self.assertScanScenarioMatches(data, len(fake))

    def test_equivalence_over_the_probe_matrix(self):
        cases = [
            (b"5 0 R", b"13"), (b"5 0 R", b"9999"), (b"9 0 R", None), (b"5 0 R", b"null"),
            (b"5 0 R", b"/Foo"), (b"5 0 R", b"(13)"), (b"5 0 R", b"<< /Length 2 >>\nstream\nab\nendstream"),
            (b"5 0 R", b"13.0"), (b"5 0 R", b"-5"), (b"5 0 R", b"1000000000000000"),
            (b"5 1 R", b"13"), (b"5 0 R", b"5 0 R"), (b"13", None), (b"13.0", None), (b"true", None),
            (b"5 0 R", b"  13  "), (b"5 0 R", b"007"), (b"5 0 R", b"+13"),
        ]
        for length, length_object in cases:
            self.assertSameWithAndWithoutFastPath(stream_pdf(length, length_object))
        self.assertSameWithAndWithoutFastPath(
            stream_pdf(b"5 0 R", b"6 0 R", extra=[(6, b"13")]))
        self.assertSameWithAndWithoutFastPath(
            stream_pdf(b"5 0 R", b"6 0 R", extra=[(6, b"5 0 R")]))

    def test_endstream_text_inside_data(self):
        content = b"ab\nendstream\ncd"
        stream, stats, _ = self.contents(stream_pdf(b"5 0 R", b"15", content))
        self.assertEqual(content, stream.stream)
        self.assertEqual(1, stats.get('length_fast_path'))

    def test_length_object_with_odd_but_valid_whitespace(self):
        for body in (b"13", b"0013"):
            stream, stats, _ = self.contents(stream_pdf(b"5 0 R", body))
            self.assertEqual(CONTENT, stream.stream)
            self.assertEqual(1, stats.get('length_fast_path'))

    def assertFallsBack(self, data):
        stream, stats, _ = self.contents(data)
        self.assertEqual(CONTENT, stream.stream)
        self.assertNotIn('length_fast_path', stats)
        self.assertGreaterEqual(stats.get('length_full_lookup', 0), 1)
        return stream

    def test_unusable_values_fall_back(self):
        for body in (b"-5", b"13.0", b"null", b"6 0 R", b"(13)", b"+13", b"13 14"):
            self.assertFallsBack(stream_pdf(b"5 0 R", body, extra=[(6, b"13")]))

    def test_generation_mismatch_falls_back(self):
        self.assertFallsBack(stream_pdf(b"5 1 R", b"13"))

    def test_free_entry_falls_back(self):
        data = build_pdf(list(HEADER_OBJECTS) + [
            (3, PAGE % b"4 0 R"),
            (4, b"<< /Length 5 0 R >>\nstream\n" + CONTENT + b"\nendstream"),
            (5, b"13")], unlisted=(5,))
        stream = self.assertFallsBack(data)
        self.assertEqual(13, stream['Length'])

    def test_offset_pointing_at_another_object_falls_back(self):
        data = stream_pdf(b"5 0 R", b"13", extra=[(6, b"999")])
        # point entry 5 at object 6, whose header number differs
        offset6 = data.index(b"6 0 obj")
        offset5 = data.index(b"5 0 obj")
        data = data.replace(b"%010d 00000 n" % offset5, b"%010d 00000 n" % offset6)
        stream, stats, _ = self.contents(data)
        self.assertEqual(CONTENT, stream.stream)
        self.assertNotIn('length_fast_path', stats)
        self.assertEqual(13, stream['Length'])

    def test_offset_past_eof_falls_back(self):
        data = stream_pdf(b"5 0 R", b"13")
        offset5 = data.index(b"5 0 obj")
        data = data.replace(b"%010d 00000 n" % offset5, b"%010d 00000 n" % (len(data) + 5000))
        stream, stats, _ = self.contents(data)
        self.assertEqual(CONTENT, stream.stream)
        self.assertNotIn('length_fast_path', stats)
        self.assertEqual(13, stream['Length'])

    def test_slightly_wrong_offset_falls_back_and_recovers(self):
        data = stream_pdf(b"5 0 R", b"13")
        offset5 = data.index(b"5 0 obj")
        data = data.replace(b"%010d 00000 n" % offset5, b"%010d 00000 n" % (offset5 + 2))
        stream, stats, _ = self.contents(data)
        self.assertEqual(CONTENT, stream.stream)
        self.assertNotIn('length_fast_path', stats)
        self.assertEqual(13, stream['Length'])

    def test_missing_endobj_falls_back(self):
        data = stream_pdf(b"5 0 R", b"13").replace(b"13\nendobj", b"13 \nendob")
        stream, stats, _ = self.contents(data)
        self.assertEqual(CONTENT, stream.stream)
        self.assertNotIn('length_fast_path', stats)

    def test_compressed_length_object_uses_the_existing_path(self):
        stream, stats, _ = self.contents(compressed_length_pdf())
        self.assertEqual(CONTENT, stream.stream)
        self.assertEqual(13, stream['Length'])
        self.assertNotIn('length_fast_path', stats)
        self.assertGreaterEqual(stats.get('length_full_lookup', 0), 1)

    def test_compressed_unusable_length_still_recovers(self):
        stream, stats, _ = self.contents(compressed_length_pdf(b"-7"))
        self.assertEqual(CONTENT, stream.stream)
        self.assertGreaterEqual(stats.get('length_full_lookup', 0), 1)

    def test_incremental_update_redefinition_wins(self):
        base = stream_pdf(b"5 0 R", b"9999")
        updated = incremental_update(base, {5: b"13"})
        stream, stats, _ = self.contents(updated)
        self.assertEqual(CONTENT, stream.stream)
        self.assertEqual(13, stream['Length'])
        self.assertEqual(1, stats.get('length_fast_path'))
        self.assertSameWithAndWithoutFastPath(updated)

    def test_incremental_update_redefinition_to_unusable_value_falls_back(self):
        base = stream_pdf(b"5 0 R", b"13")
        updated = incremental_update(base, {5: b"13.5"})
        stream, stats, _ = self.contents(updated)
        self.assertEqual(CONTENT, stream.stream)
        self.assertNotIn('length_fast_path', stats)

    def test_already_registered_length_object_is_not_read_again(self):
        document = self.open(stream_pdf(b"5 0 R", b"13"))
        self.assertEqual(13, document.parser.locate_object(5, 0))
        self.assertIsNone(document.parser._plain_integer_object(5, 0))


if __name__ == '__main__':
    unittest.main()
