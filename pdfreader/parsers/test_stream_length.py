"""/Length is a hint: unusable values must fall back to scanning for ``endstream``."""
import io
import logging
import threading
import time
import unittest

from ..buffer import Buffer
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


def run_with_timeout(func, timeout):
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

    def contents(self, data, timeout=10):
        def parse():
            document = PDFDocument(io.BytesIO(data))
            return next(iter(document.pages())).Contents
        return run_with_timeout(parse, timeout)

    def assertRecovered(self, data, timeout=10):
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

        streams = self.contents(data, timeout=60)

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

    def assertAllStreamsRecovered(self, data, count, timeout=5):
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

        for stream in run_with_timeout(parse_all, 10):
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

    def test_unrecoverable_stream_raises_a_pdf_exception(self):
        parser = BasicTypesParser(b"stream\nabc without end")

        with self.assertRaises(PDFException) as ctx:
            parser._stream({'Length': 3})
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


if __name__ == '__main__':
    unittest.main()
