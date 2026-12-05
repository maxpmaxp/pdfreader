"""Malformed page trees, resources and lexical oddities (issues 247 and 248)."""

import io
import logging
import unittest

from . import PDFDocument, PDFException, SimplePDFViewer
from .parsers.base import BasicTypesParser
from .parsers.content import ContentParser


def build_pdf(objects, rows=None):
    """Classic-xref PDF from ``{number: body}``; ``rows`` replaces the table rows."""
    out = bytearray(b"%PDF-1.4\n")
    offsets = {}
    for number in sorted(objects):
        offsets[number] = len(out)
        out += b"%d 0 obj\n" % number + objects[number] + b"\nendobj\n"
    size = max(objects) + 1
    start = len(out)
    out += b"xref\n"
    if rows is None:
        out += b"0 %d\n0000000000 65535 f \n" % size
        for number in range(1, size):
            if number in offsets:
                out += b"%010d 00000 n \n" % offsets[number]
            else:
                out += b"0000000000 00000 f \n"
    else:
        out += rows(offsets, size)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (size, start)
    return bytes(out)


def tree_pdf(page_extra=b"", pages_extra=b"", kids=b"[3 0 R]", extra=None,
             content=b"BT /F1 12 Tf (Hi) Tj ET"):
    objects = {
        1: b"<< /Type /Catalog /Pages 2 0 R >>",
        2: b"<< /Type /Pages /Kids " + kids + b" /Count 1 " + pages_extra + b">>",
        3: b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 100 100] "
           b"/Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> " + page_extra + b">>",
        4: b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream",
        5: b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    }
    objects.update(extra or {})
    return build_pdf(objects)


def render_text(data):
    viewer = SimplePDFViewer(io.BytesIO(data))
    viewer.render()
    return viewer.canvas.strings


class QuietTestCase(unittest.TestCase):

    def setUp(self):
        logging.disable(logging.CRITICAL)
        self.addCleanup(logging.disable, logging.NOTSET)


class NonNameTypeTestCase(QuietTestCase):
    """/Type and /Subtype that are dictionaries or arrays are not names."""

    def test_catalog_with_a_dictionary_type_opens(self):
        data = tree_pdf(extra={1: b"<< /Type << /A 1 >> /Pages 2 0 R >>"})
        document = PDFDocument(io.BytesIO(data))
        self.assertEqual(len(list(document.pages())), 1)

    def test_page_with_an_array_type_opens(self):
        data = tree_pdf(extra={3: b"<< /Type [1] /Parent 2 0 R /Contents 4 0 R "
                                  b"/Resources << /Font << /F1 5 0 R >> >> >>"})
        document = PDFDocument(io.BytesIO(data))
        try:
            list(document.pages())
        except PDFException:
            pass

    def test_stream_with_a_dictionary_type_opens(self):
        data = tree_pdf(extra={4: b"<< /Type << >> /Subtype [1] /Length 23 >>\nstream\n"
                                  b"BT /F1 12 Tf (Hi) Tj ET\nendstream"})
        self.assertEqual(render_text(data), ["Hi"])


class MalformedResourcesTestCase(QuietTestCase):

    def assertContract(self, data):
        try:
            render_text(data)
        except PDFException:
            pass

    def test_non_dictionary_parent_ends_the_inheritance_chain(self):
        for parent in (b"-1", b"[1 2]", b"(x)", b"/Name"):
            data = tree_pdf(extra={3: b"<< /Type /Page /Parent " + parent + b" /Contents 4 0 R "
                                      b"/Resources << /Font << /F1 5 0 R >> >> >>"})
            self.assertEqual(render_text(data), ["Hi"], parent)

    def test_array_where_a_resource_dictionary_is_expected(self):
        for entry in (b"/Font [5 0 R]", b"/XObject [(a)]", b"/Font ['a']"):
            data = tree_pdf(extra={3: b"<< /Type /Page /Parent 2 0 R /Contents 4 0 R "
                                      b"/Resources << " + entry + b" >> >>"})
            self.assertContract(data)

    def test_resources_that_is_a_stream(self):
        data = tree_pdf(extra={3: b"<< /Type /Page /Parent 2 0 R /Contents 4 0 R "
                                  b"/Resources 4 0 R >>"})
        self.assertContract(data)

    def test_procset_with_a_stream_entry(self):
        data = tree_pdf(extra={3: b"<< /Type /Page /Parent 2 0 R /Contents 4 0 R "
                                  b"/Resources << /ProcSet [4 0 R] >> >>"})
        self.assertContract(data)


class PageTreeNodePagesTestCase(QuietTestCase):

    def pages(self, kids, extra):
        objects = {
            1: b"<< /Type /Catalog /Pages 2 0 R >>",
            2: b"<< /Type /Pages /Kids " + kids + b" /Count 1 >>",
        }
        objects.update(extra)
        document = PDFDocument(io.BytesIO(build_pdf(objects)))
        return document, list(document.root.Pages.pages())

    def page_body(self, label=b"P"):
        return b"<< /Type /Page /Parent 2 0 R /Label (" + label + b") >>"

    def test_ordinary_tree(self):
        _, pages = self.pages(b"[3 0 R 4 0 R]", {3: self.page_body(b"A"), 4: self.page_body(b"B")})
        self.assertEqual([p.Label for p in pages], [b"A", b"B"])

    def test_shared_page_counts_once(self):
        _, pages = self.pages(b"[3 0 R 3 0 R]", {3: self.page_body()})
        self.assertEqual(len(pages), 1)

    def test_kids_cycle_ends(self):
        _, pages = self.pages(
            b"[3 0 R]",
            {3: b"<< /Type /Pages /Parent 2 0 R /Kids [2 0 R 4 0 R] /Count 1 >>",
             4: self.page_body()})
        self.assertEqual(len(pages), 1)

    def test_bad_entries_are_skipped(self):
        _, pages = self.pages(
            b"[5 (x) null [1] 99 0 R 3 0 R << /Type /Page >>]", {3: self.page_body()})
        self.assertEqual(len(pages), 2)

    def test_kids_that_is_not_an_array(self):
        _, pages = self.pages(
            b"[3 0 R 4 0 R]",
            {3: b"<< /Type /Pages /Parent 2 0 R /Kids 7 /Count 1 >>", 4: self.page_body()})
        self.assertEqual(len(pages), 1)

    def test_untyped_dictionary_is_a_node_with_kids_else_a_page(self):
        _, pages = self.pages(
            b"[3 0 R 5 0 R]",
            {3: b"<< /Kids [4 0 R] >>", 4: self.page_body(b"A"), 5: b"<< /Label (B) >>"})
        self.assertEqual([p.Label for p in pages], [b"A", b"B"])

    def test_deeply_nested_tree_does_not_recurse(self):
        depth = 400
        extra = {}
        for number in range(3, 3 + depth):
            extra[number] = b"<< /Type /Pages /Kids [%d 0 R] /Count 1 >>" % (number + 1)
        extra[3 + depth] = self.page_body()
        _, pages = self.pages(b"[3 0 R]", extra)
        self.assertEqual(len(pages), 1)


class NameDecodingTestCase(unittest.TestCase):
    """Names are Latin-1 (documented deviation from ISO 32000-2): one byte, one character."""

    def test_escaped_bytes_are_latin1_characters(self):
        self.assertEqual(BasicTypesParser(b"/#C3#A9", 0).name(), "\xc3\xa9")
        self.assertEqual(BasicTypesParser(b"/#E9", 0).name(), "\xe9")

    def test_utf8_and_latin1_spellings_stay_distinct_keys(self):
        parser = BasicTypesParser(b"<< /#C3#A9 1 /#E9 2 >>", 0)
        self.assertEqual(len(parser.dictionary()), 2)

    def test_name_bytes_can_be_recovered(self):
        name = BasicTypesParser(b"/Caf#C3#A9", 0).name()
        self.assertEqual(name.encode("latin-1").decode("utf-8"), "Caf\xe9")


class XrefDuplicateRowsTestCase(QuietTestCase):

    def test_in_use_row_wins_over_a_free_row_of_the_same_revision(self):
        def rows(offsets, size):
            table = b"0 3\n0000000000 65535 f \n%010d 00000 n \n%010d 00000 n \n" % (
                offsets[1], offsets[2])
            # a damaged second subsection lists object 3 as in use and as free
            table += b"3 1\n0000000000 00000 f \n"
            table += b"3 %d\n" % (size - 3)
            table += b"%010d 00000 n \n" % offsets[3]
            for number in range(4, size):
                table += b"%010d 00000 n \n" % offsets[number]
            return table
        objects = {
            1: b"<< /Type /Catalog /Pages 2 0 R >>",
            2: b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            3: b"<< /Type /Page /Parent 2 0 R /Label (kept) >>",
        }
        document = PDFDocument(io.BytesIO(build_pdf(objects, rows=rows)))
        self.assertEqual([p.Label for p in document.pages()], [b"kept"])


class StreamKeywordTestCase(QuietTestCase):

    def test_blanks_before_the_eol_are_not_data(self):
        for keyword in (b"stream \n", b"stream\t\r\n", b"stream  \r"):
            stream = BasicTypesParser(keyword + b"abc\nendstream", 0)._stream({"Length": 3})
            self.assertEqual(stream.stream, b"abc", keyword)

    def test_blanks_followed_by_data_are_data(self):
        stream = BasicTypesParser(b"stream  abc\nendstream", 0)._stream({"Length": 5})
        self.assertEqual(stream.stream, b"  abc")

    def test_document_stream_without_endstream_keeps_what_was_read(self):
        content = b"BT /F1 12 Tf (Hi) Tj ET"
        data = tree_pdf(extra={4: b"<< /Length 23 >>\nstream\n" + content})
        self.assertEqual(render_text(data), ["Hi"])

    def test_document_stream_without_endstream_or_length(self):
        content = b"BT /F1 12 Tf (Hi) Tj ET"
        data = tree_pdf(extra={4: b"<< >>\nstream\n" + content})
        self.assertEqual(render_text(data), ["Hi"])


class ContentNumberTestCase(QuietTestCase):

    def operands(self, source):
        return [(op.name, op.args) for op in ContentParser(source).objects()]

    def test_sign_and_point_without_digits_read_as_zero(self):
        for token in (b"-.", b"+-", b".", b"+", b"-"):
            self.assertEqual(self.operands(b"1 " + token + b" m"), [("m", [1, 0])], token)

    def test_doubled_sign_is_one_sign(self):
        self.assertEqual(self.operands(b"--5 m"), [("m", [-5])])

    def test_exponent_is_read_as_the_number_it_means(self):
        self.assertEqual(self.operands(b"1e3 m"), [("m", [1000])])
        [(name, args)] = self.operands(b"2.5E-1 m")
        self.assertEqual(float(args[0]), 0.25)

    def test_e_that_is_not_an_exponent_stays_a_token(self):
        self.assertEqual(
            [name for name, _ in self.operands(b"1 ex m")], ["ex", "m"])

    def test_exponent_is_not_read_outside_content_streams(self):
        parser = BasicTypesParser(b"1e5", 0)
        self.assertEqual(parser.numeric(), 1)
        self.assertEqual(parser.current, b"e")

    def test_invalid_number_does_not_hide_the_following_operators(self):
        self.assertEqual(
            self.operands(b"1 2 m -. l 3 4 l"),
            [("m", [1, 2]), ("l", [0]), ("l", [3, 4])])


class InlineImageEndTestCase(QuietTestCase):

    def images(self, source):
        return [(type(op).__name__, getattr(op, "data", None)) for op in ContentParser(source).objects()]

    def test_nul_right_after_ei_is_a_separator(self):
        head = b"BI /W 1 /H 1 /CS /G /BPC 8 ID \x80 EI"
        for tail in (b"\x00Q", b"\x00 Q", b"\x00\nQ", b"\x00"):
            result = self.images(head + tail)
            self.assertEqual(result[0], ("InlineImage", b"\x80"), tail)

    def test_nul_after_ei_inside_data_of_known_length_is_data(self):
        data = b"a EI\x00b"
        source = b"BI /W 6 /H 1 /CS /G /BPC 8 ID " + data + b" EI Q"
        self.assertEqual(self.images(source)[0], ("InlineImage", data))

    def test_nul_after_other_white_space_is_still_binary_data(self):
        source = b"BI /W 1 /H 1 /CS /G /BPC 8 ID \x80 EI \x00\x01 xx EI Q"
        self.assertEqual(self.images(source)[0][0], "InlineImage")


if __name__ == "__main__":
    unittest.main()
