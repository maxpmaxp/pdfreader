"""Hostile input must raise PDFException, not RecursionError, TypeError, ValueError or OverflowError."""
import io
import sys
import threading
import unittest
from collections import OrderedDict

from .. import PDFDocument, SimplePDFViewer
from ..exceptions import ParserException, PDFException
from ..viewer.test_glyph_diagnostics import _object, _pdf, _stream
from . import base
from .base import BasicTypesParser, MAX_NESTING_DEPTH
from .content import ContentParser
from .document import PDFParser

DEEP = 100000


def one_page_pdf(page_entries=b"", content=b"BT ET"):
    objects = OrderedDict()
    objects[1] = b"<< /Type /Catalog /Pages 2 0 R >>"
    objects[2] = b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>"
    objects[3] = (b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 100 100] /Contents 4 0 R "
                  + page_entries + b" >>")
    objects[4] = _stream(content)
    return _pdf(objects)


def read_everything(data):
    document = PDFDocument(io.BytesIO(data))
    list(document.pages())
    SimplePDFViewer(io.BytesIO(data)).render()


class NestingTests(unittest.TestCase):

    def test_deep_values_raise_parser_exception(self):
        for opening in (b"[", b"<</A ", b"("):
            for depth in (MAX_NESTING_DEPTH + 1, 1000, DEEP):
                with self.subTest(opening=opening, depth=depth):
                    with self.assertRaisesRegex(ParserException, "nested"):
                        BasicTypesParser(opening * depth).object()

    def test_closed_deep_values_raise_parser_exception(self):
        text = b"[" * 1000 + b"]" * 1000
        with self.assertRaisesRegex(ParserException, "nested"):
            BasicTypesParser(text).object()
        text = b"(" * 1000 + b")" * 1000
        with self.assertRaisesRegex(ParserException, "nested"):
            BasicTypesParser(text).object()

    def test_nesting_up_to_the_limit_is_parsed(self):
        depth = MAX_NESTING_DEPTH - 1
        value = BasicTypesParser(b"[" * depth + b"1" + b"]" * depth).object()
        for _ in range(depth - 1):
            value = value[0]
        self.assertEqual(value, [1])
        value = BasicTypesParser(b"<</A " * depth + b"1" + b" >>" * depth).object()
        for _ in range(depth - 1):
            value = value["A"]
        self.assertEqual(value, {"A": 1})
        text = b"(" * depth + b"x" + b")" * depth
        self.assertEqual(BasicTypesParser(text).string(), text[1:-1])

    def test_parser_is_usable_after_the_error(self):
        parser = BasicTypesParser(b"[" * 1000 + b" 1 2 3")
        with self.assertRaises(ParserException):
            parser.object()
        self.assertEqual(parser._depth, 0)
        self.assertEqual(BasicTypesParser(b"[[1] [2]]").object(), [[1], [2]])

    def test_deep_dictionary_value_in_a_document(self):
        for opening in (b"[", b"<</A ", b"("):
            with self.subTest(opening=opening):
                with self.assertRaises(PDFException):
                    read_everything(one_page_pdf(b"/X " + opening * DEEP))

    def test_deep_content_operand(self):
        for opening, closing in ((b"[", b""), (b"<</A ", b""), (b"(", b""), (b"[", b"]" * 20000)):
            with self.subTest(opening=opening):
                content = opening * 20000 + closing + b" TJ"
                with self.assertRaises(ParserException):
                    list(ContentParser(content).objects())
                with self.assertRaises(PDFException):
                    read_everything(one_page_pdf(content=content))

    def test_deep_inline_image_dictionary(self):
        content = b"BI /X " + b"[" * DEEP + b" ID x EI"
        with self.assertRaises(ParserException):
            list(ContentParser(content).objects())
        content = b"[ BI /X " + b"[" * (MAX_NESTING_DEPTH - 2) + b" ID x EI"
        with self.assertRaises(ParserException):
            list(ContentParser(content).objects())

    def test_limit_holds_under_a_lower_recursion_limit(self):
        # the interpreter limit is hit before MAX_NESTING_DEPTH is
        def frames():
            frame, depth = sys._getframe(), 0
            while frame is not None:
                frame, depth = frame.f_back, depth + 1
            return depth

        original = sys.getrecursionlimit()
        sys.setrecursionlimit(frames() + 60)
        try:
            for opening in (b"[", b"<</A ", b"("):
                with self.assertRaises(ParserException):
                    BasicTypesParser(opening * (MAX_NESTING_DEPTH - 5)).object()
        finally:
            sys.setrecursionlimit(original)

    def test_limit_holds_in_a_thread(self):
        errors = []

        def parse():
            try:
                BasicTypesParser(b"[" * DEEP).object()
            except BaseException as error:  # reported to the main thread
                errors.append(error)

        thread = threading.Thread(target=parse)
        thread.start()
        thread.join()
        self.assertEqual(len(errors), 1)
        self.assertIsInstance(errors[0], ParserException)

    def test_limit_is_a_module_setting(self):
        original = base.MAX_NESTING_DEPTH
        base.MAX_NESTING_DEPTH = 3
        try:
            self.assertEqual(BasicTypesParser(b"[[1]]").object(), [[1]])
            with self.assertRaises(ParserException):
                BasicTypesParser(b"[[[[1]]]]").object()
        finally:
            base.MAX_NESTING_DEPTH = original


class UnterminatedInputTests(unittest.TestCase):

    def test_input_ending_inside_a_value(self):
        cases = (
            (BasicTypesParser, b"[1 2", "array"),
            (BasicTypesParser, b"[", "array"),
            (BasicTypesParser, b"[ % comment", "array"),
            (BasicTypesParser, b"<</A 1 /B ", "dictionary"),
            (BasicTypesParser, b"<</A ", "dictionary"),
            (BasicTypesParser, b"  ", "object"),
            (BasicTypesParser, b"% comment", "object"),
        )
        for parser_class, text, method in cases:
            with self.subTest(text=text):
                with self.assertRaises(ParserException):
                    getattr(parser_class(text), method)()

    def test_content_stream_ending_inside_a_value(self):
        for text in (b"1 0 0 [ % c", b"1 0 0 [1 2", b"BT <</A "):
            with self.subTest(text=text):
                with self.assertRaises(ParserException):
                    list(ContentParser(text).objects())

    def test_content_stream_ending_after_a_comment_or_keyword(self):
        self.assertEqual(len(list(ContentParser(b"BT ET %c").objects())), 2)
        list(ContentParser(b"BT ET n").objects())
        list(ContentParser(b"BT ET t").objects())
        list(ContentParser(b"BT ET f").objects())

    def test_xref_section_ending_inside_the_range(self):
        for text in (b"xref\n0", b"xref\n0 ", b"xref\n0 5"):
            with self.subTest(text=text):
                with self.assertRaises(ParserException):
                    PDFParser(text).direct_xref()


class NumberAndOffsetTests(unittest.TestCase):

    @unittest.skipUnless(hasattr(sys, "get_int_max_str_digits"),
                         "this interpreter converts integers of any length")
    def test_huge_integer(self):
        digits = b"9" * 5000
        with self.assertRaisesRegex(ParserException, "too many digits"):
            BasicTypesParser(digits).numeric()
        with self.assertRaises(ParserException):
            PDFParser(b"startxref\n" + digits).startxref()
        with self.assertRaises(PDFException):
            read_everything(one_page_pdf(b"/X " + digits))
        with self.assertRaises(PDFException):
            read_everything(one_page_pdf(content=digits + b" Td"))
        with self.assertRaises(PDFException):
            read_everything(one_page_pdf(b"/X " + digits + b" 0 R"))

    def test_large_integer_below_the_conversion_limit_is_parsed(self):
        self.assertEqual(BasicTypesParser(b"9" * 500).numeric(), int("9" * 500))

    def test_startxref_beyond_any_file(self):
        data = one_page_pdf()
        marker = data.rfind(b"startxref")
        for value in (10 ** 30, 2 ** 63, 2 ** 70):
            with self.subTest(value=value):
                broken = data[:marker] + b"startxref\n" + str(value).encode() + b"\n%%EOF\n"
                # the table cannot be reached: it is rebuilt by scanning the file
                with self.assertLogs("pdfreader", level="WARNING"):
                    document = PDFDocument(io.BytesIO(broken))
                self.assertEqual(document.root.Type, "Catalog")

    def test_prev_of_the_wrong_type(self):
        data = one_page_pdf()
        for value in (b"1.5", b"(abc)", b"/N", b"[1]", b"true", b"-5",
                      b"1000000000000000000000000000000", b"9223372036854775808"):
            with self.subTest(value=value):
                broken = data.replace(b"/Root 1 0 R", b"/Root 1 0 R /Prev " + value)
                with self.assertLogs("pdfreader", level="WARNING"):
                    document = PDFDocument(io.BytesIO(broken))
                self.assertEqual(document.root.Type, "Catalog")

    def test_prev_of_an_xref_stream_of_the_wrong_type(self):
        for value in (b"1.5", b"(abc)", b"10000000000000000000000000000000"):
            with self.subTest(value=value):
                with self.assertLogs("pdfreader", level="WARNING"):
                    document = PDFDocument(io.BytesIO(xref_stream_pdf(b"/Prev " + value)))
                self.assertEqual(document.root.Type, "Catalog")

    def test_valid_xref_stream_opens(self):
        self.assertEqual(len(PDFDocument(io.BytesIO(xref_stream_pdf())).trailer.xrefs), 1)


def xref_stream_pdf(xref_entries=b"", object_stream_entries=b"/N 1 /First 4", payload=b"2 0 <<>> "):
    out = bytearray(b"%PDF-1.5\n")
    offsets = {}
    offsets[1] = len(out)
    out += _object(1, b"<< /Type /Catalog /Pages 2 0 R >>")
    offsets[3] = len(out)
    out += _object(3, _stream(payload, prefix=b"/Type /ObjStm " + object_stream_entries))
    xref_at = len(out)
    rows = b"\x00\x00\x00\x00\x00\xff"
    rows += b"\x01" + offsets[1].to_bytes(4, "big") + b"\x00"
    rows += b"\x02" + (3).to_bytes(4, "big") + b"\x00"
    rows += b"\x01" + offsets[3].to_bytes(4, "big") + b"\x00"
    rows += b"\x01" + xref_at.to_bytes(4, "big") + b"\x00"
    out += _object(4, _stream(
        rows, prefix=b"/Type /XRef /Size 5 /W [1 4 1] /Root 1 0 R " + xref_entries))
    out += b"startxref\n" + str(xref_at).encode() + b"\n%%EOF\n"
    return bytes(out)


class ObjectStreamTests(unittest.TestCase):

    def open_and_resolve(self, **kwargs):
        document = PDFDocument(io.BytesIO(xref_stream_pdf(**kwargs)))
        return document.locate_object(2, 0)

    def assert_contract(self, **kwargs):
        # an unusable object stream makes its objects null or raises a PDFException
        try:
            self.open_and_resolve(**kwargs)
        except PDFException:
            pass

    def test_valid_object_stream(self):
        self.assertEqual(self.open_and_resolve(), {})

    def test_first_beyond_the_data(self):
        for first in (b"1000000000", b"-1", b"1" + b"0" * 30, b"(a)", b"1.5", b"true"):
            with self.subTest(first=first):
                self.assert_contract(object_stream_entries=b"/N 1 /First " + first)

    def test_n_of_the_wrong_type(self):
        for n in (b"(a)", b"1.5", b"true", b"[1]"):
            with self.subTest(n=n):
                self.assert_contract(object_stream_entries=b"/N " + n + b" /First 4")

    def test_missing_n(self):
        self.assert_contract(object_stream_entries=b"/First 4")


if __name__ == "__main__":
    unittest.main()
