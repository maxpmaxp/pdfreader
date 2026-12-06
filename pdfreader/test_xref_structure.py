"""Cross-reference structure: hybrid files, mixed chains and recovery."""
import io
import logging
import os
import unittest
import zlib

from . import PDFDocument
from .exceptions import ParseException
from .parsers.document import RegistryPDFParser
from .registry import Registry


class Builder(object):
    """Assembles a PDF file piece by piece and remembers object offsets."""

    def __init__(self, header=b"%PDF-1.5\n"):
        self.data = bytearray(header)
        self.offsets = {}

    def obj(self, num, body, gen=0):
        self.offsets[num] = len(self.data)
        self.data += "{} {} obj\n".format(num, gen).encode() + body + b"\nendobj\n"
        return self.offsets[num]

    def raw(self, chunk):
        offset = len(self.data)
        self.data += chunk
        return offset

    def classic(self, entries, trailer, prev=None, stm=None):
        """``entries``: {num: offset or None (free)}. Returns the section offset."""
        offset = len(self.data)
        out = b"xref\n"
        for num in sorted(entries):
            if entries[num] is None:
                out += "{} 1\n0000000000 00000 f \n".format(num).encode()
            else:
                out += "{} 1\n{:010d} 00000 n \n".format(num, entries[num]).encode()
        extra = b""
        if prev is not None:
            extra += b" /Prev %d" % prev
        if stm is not None:
            extra += b" /XRefStm %d" % stm
        out += b"trailer\n<< " + trailer + extra + b" >>\n"
        self.data += out
        return offset

    def xref_stream(self, num, entries, trailer, prev=None):
        """``entries``: {objnum: (type, field2, field3)}. Returns the object offset."""
        nums = sorted(entries)
        rows = b""
        for n in nums:
            t, f2, f3 = entries[n]
            rows += bytes([t]) + f2.to_bytes(4, "big") + f3.to_bytes(2, "big")
        index = b" ".join(b"%d 1" % n for n in nums)
        extra = b" /Prev %d" % prev if prev is not None else b""
        body = (
            b"<< /Type /XRef /W [1 4 2] /Index [" + index + b"] " + trailer + extra
            + b" /Length %d >>\nstream\n" % len(rows) + rows + b"\nendstream"
        )
        return self.obj(num, body)

    def finish(self, startxref):
        self.data += b"startxref\n%d\n%%%%EOF\n" % startxref
        return bytes(self.data)


def open_pdf(data):
    return PDFDocument(io.BytesIO(data))


def catalog_pdf_parts(builder):
    builder.obj(1, b"<< /Type /Catalog /Pages 2 0 R >>")
    builder.obj(2, b"<< /Type /Pages /Kids [] /Count 0 >>")
    builder.obj(3, b"(old)")


class HybridReferenceTest(unittest.TestCase):

    def test_object_superseded_through_xrefstm_is_found(self):
        b = Builder()
        catalog_pdf_parts(b)
        first = b.classic(
            {0: None, 1: b.offsets[1], 2: b.offsets[2], 3: b.offsets[3]},
            b"/Size 4 /Root 1 0 R",
        )
        # update: the new object 3 is only reachable through the xref stream,
        # the classic table of this section lists the number as free
        b.obj(3, b"(new)")
        stm = b.xref_stream(4, {3: (1, b.offsets[3], 0)}, b"/Size 5")
        last = b.classic(
            {3: None}, b"/Size 5 /Root 1 0 R", prev=first, stm=stm,
        )
        doc = open_pdf(b.finish(last))
        self.assertEqual(bytes(doc.locate_object(3, 0)), b"new")

    def test_table_entry_wins_over_xrefstm_entry_that_is_in_use(self):
        b = Builder()
        catalog_pdf_parts(b)
        stale = b.offsets[3]
        b.obj(3, b"(table)")
        table_offset = b.offsets[3]
        stm = b.xref_stream(4, {3: (1, stale, 0)}, b"/Size 5")
        last = b.classic(
            {0: None, 1: b.offsets[1], 2: b.offsets[2], 3: table_offset},
            b"/Size 5 /Root 1 0 R", stm=stm,
        )
        doc = open_pdf(b.finish(last))
        self.assertEqual(bytes(doc.locate_object(3, 0)), b"table")

    def test_compressed_object_listed_only_in_xrefstm(self):
        b = Builder()
        b.obj(1, b"<< /Type /Catalog /Pages 2 0 R >>")
        b.obj(2, b"<< /Type /Pages /Kids [] /Count 0 >>")
        objstm_payload = b"7 0 (packed)"
        b.obj(
            5,
            b"<< /Type /ObjStm /N 1 /First 4 /Length %d >>\nstream\n" % len(objstm_payload)
            + objstm_payload + b"\nendstream",
        )
        stm = b.xref_stream(6, {7: (2, 5, 0)}, b"/Size 8")
        last = b.classic(
            {0: None, 1: b.offsets[1], 2: b.offsets[2], 5: b.offsets[5], 7: None},
            b"/Size 8 /Root 1 0 R", stm=stm,
        )
        doc = open_pdf(b.finish(last))
        self.assertEqual(bytes(doc.locate_object(7, 0)), b"packed")


class ObjectStreamStringBytesTest(unittest.TestCase):
    """Strings in an object stream keep their bytes, like strings of a plain object."""

    ALL_BYTES = bytes(bytearray(range(256)))

    def read_both(self, body, compress=False):
        b = Builder()
        b.obj(1, b"<< /Type /Catalog /Pages 2 0 R >>")
        b.obj(2, b"<< /Type /Pages /Kids [] /Count 0 >>")
        b.obj(3, body)
        payload = b"7 0 " + body
        flt = b""
        if compress:
            payload, flt = zlib.compress(payload), b" /Filter /FlateDecode"
        b.obj(
            5,
            b"<< /Type /ObjStm /N 1 /First 4" + flt + b" /Length %d >>\nstream\n" % len(payload)
            + payload + b"\nendstream",
        )
        stm = b.xref_stream(6, {7: (2, 5, 0)}, b"/Size 8")
        last = b.classic(
            {0: None, 1: b.offsets[1], 2: b.offsets[2], 3: b.offsets[3], 5: b.offsets[5], 7: None},
            b"/Size 8 /Root 1 0 R", stm=stm,
        )
        doc = open_pdf(b.finish(last))
        return doc.locate_object(3, 0), doc.locate_object(7, 0)

    def test_non_ascii_bytes_survive(self):
        escaped = b"(" + b"".join(b"\\%03o" % value for value in bytearray(self.ALL_BYTES)) + b")"
        cases = (
            (b"(caf\xe9)", b"caf\xe9"),
            (escaped, self.ALL_BYTES),
            (b"<< /K [(\xe9\xff)] >>", None),
            (b"<636166E9>", None),
        )
        for body, expected in cases:
            for compress in (False, True):
                with self.subTest(body=body[:20], compress=compress):
                    plain, packed = self.read_both(body, compress)
                    self.assertEqual(plain, packed)
                    if expected is not None:
                        self.assertEqual(bytes(packed), expected)


class MixedChainTest(unittest.TestCase):

    def test_classic_trailer_with_prev_pointing_at_xref_stream(self):
        b = Builder()
        catalog_pdf_parts(b)
        first = b.xref_stream(
            4,
            {1: (1, b.offsets[1], 0), 2: (1, b.offsets[2], 0), 3: (1, b.offsets[3], 0)},
            b"/Size 5 /Root 1 0 R",
        )
        b.obj(3, b"(new)")
        last = b.classic({3: b.offsets[3]}, b"/Size 5 /Root 1 0 R", prev=first)
        doc = open_pdf(b.finish(last))
        self.assertEqual(bytes(doc.locate_object(3, 0)), b"new")
        self.assertEqual(len(doc.trailer.xrefs), 2)

    def test_xref_stream_with_prev_pointing_at_classic_table(self):
        b = Builder()
        catalog_pdf_parts(b)
        first = b.classic(
            {0: None, 1: b.offsets[1], 2: b.offsets[2], 3: b.offsets[3]},
            b"/Size 4 /Root 1 0 R",
        )
        b.obj(3, b"(new)")
        last = b.xref_stream(
            4, {3: (1, b.offsets[3], 0)}, b"/Size 5 /Root 1 0 R", prev=first,
        )
        doc = open_pdf(b.finish(last))
        self.assertEqual(bytes(doc.locate_object(3, 0)), b"new")
        self.assertEqual(doc.root.Type, "Catalog")


class XrefRecoveryTest(unittest.TestCase):

    def simple(self, startxref_delta=0, table=None, trailer_keyword=b"trailer",
               tail=b"", with_startxref=True):
        b = Builder(b"%PDF-1.4\n")
        catalog_pdf_parts(b)
        offset = len(b.data)
        out = table if table is not None else (
            b"xref\n0 4\n0000000000 65535 f \n"
            + b"".join(
                "{:010d} 00000 n \n".format(b.offsets[n]).encode() for n in (1, 2, 3)
            )
        )
        b.raw(out + trailer_keyword + b"\n<< /Size 4 /Root 1 0 R >>\n")
        if with_startxref:
            b.raw(b"startxref\n%d\n%%%%EOF\n" % (offset + startxref_delta))
        else:
            b.raw(b"%%EOF\n")
        b.raw(tail)
        return bytes(b.data)

    def assert_recovered(self, data):
        with self.assertLogs("pdfreader", level=logging.WARNING):
            doc = open_pdf(data)
        self.assertEqual(doc.root.Type, "Catalog")
        self.assertEqual(bytes(doc.locate_object(3, 0)), b"old")

    def test_valid_file_does_not_warn(self):
        data = self.simple()
        with self.assertLogs("pdfreader", level=logging.WARNING) as captured:
            logging.getLogger("pdfreader").warning("sentinel")
            open_pdf(data)
        self.assertEqual(["WARNING:pdfreader:sentinel"], captured.output)

    def test_startxref_off_by_one_byte(self):
        self.assert_recovered(self.simple(startxref_delta=1))

    def test_startxref_pointing_into_the_previous_object(self):
        self.assert_recovered(self.simple(startxref_delta=-4))

    def test_startxref_pointing_at_whitespace_before_the_table(self):
        doc = open_pdf(self.simple(startxref_delta=-1))
        self.assertEqual(bytes(doc.locate_object(3, 0)), b"old")

    def test_startxref_beyond_the_file(self):
        self.assert_recovered(self.simple(startxref_delta=100000))

    def test_wrong_subsection_count(self):
        table = (
            b"xref\n0 9\n0000000000 65535 f \n0000000009 00000 n \n"
        )
        self.assert_recovered(self.simple(table=table))

    def test_missing_trailer_keyword(self):
        self.assert_recovered(self.simple(trailer_keyword=b""))

    def test_more_than_1024_bytes_after_eof(self):
        self.assert_recovered(self.simple(tail=b"\n" + b" " * 2000))

    def test_missing_startxref(self):
        self.assert_recovered(self.simple(with_startxref=False))

    def test_no_recovery_possible_keeps_clear_error(self):
        data = b"%PDF-1.4\n1 0 obj\n(x)\nendobj\nstartxref\n5\n%%EOF\n"
        with self.assertRaises(ParseException) as caught:
            open_pdf(data)
        self.assertTrue(caught.exception.recovery_action)
        self.assertIn("recover", str(caught.exception))

    def test_recovery_prefers_the_newest_revision(self):
        b = Builder(b"%PDF-1.4\n")
        catalog_pdf_parts(b)
        b.obj(3, b"(new)")
        b.raw(b"trailer\n<< /Size 4 /Root 1 0 R >>\nstartxref\n999999\n%%EOF\n")
        doc = open_pdf(bytes(b.data))
        self.assertEqual(bytes(doc.locate_object(3, 0)), b"new")

    def test_recovery_from_xref_stream_dictionary(self):
        b = Builder()
        catalog_pdf_parts(b)
        b.xref_stream(4, {1: (1, b.offsets[1], 0)}, b"/Size 5 /Root 1 0 R")
        data = b.finish(7)
        with self.assertLogs("pdfreader", level=logging.WARNING):
            doc = open_pdf(data)
        self.assertEqual(doc.root.Type, "Catalog")

    def test_recovery_finds_catalog_without_trailer(self):
        b = Builder(b"%PDF-1.4\n")
        catalog_pdf_parts(b)
        data = b.finish(3)
        with self.assertLogs("pdfreader", level=logging.WARNING):
            doc = open_pdf(data)
        self.assertEqual(doc.root.Type, "Catalog")

    def test_header_relative_offsets_after_junk(self):
        b = Builder(b"%PDF-1.4\n")
        catalog_pdf_parts(b)
        offset = len(b.data)
        b.raw(
            b"xref\n0 4\n0000000000 65535 f \n"
            + b"".join(
                "{:010d} 00000 n \n".format(b.offsets[n]).encode() for n in (1, 2, 3)
            )
            + b"trailer\n<< /Size 4 /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % offset
        )
        junk = b"JUNK-BEFORE-HEADER\n"
        doc = open_pdf(junk + bytes(b.data))
        self.assertEqual(doc.root.Type, "Catalog")
        self.assertEqual(bytes(doc.locate_object(3, 0)), b"old")


class RecoveryRobustnessTest(unittest.TestCase):
    HEAD = (
        b"%PDF-1.4\n1 0 obj\n<</Type/Catalog/Pages 2 0 R>>\nendobj\n"
        b"2 0 obj\n<</Type/Pages/Kids[]/Count 0>>\nendobj\n"
    )
    TAIL = b"trailer\n<</Root 1 0 R>>\nstartxref\n99999\n%%EOF"

    def entries(self, data):
        with self.assertLogs("pdfreader", level=logging.WARNING):
            doc = open_pdf(data)
        return doc.trailer.xrefs[0].in_use

    def test_streams_without_endstream_are_scanned_in_linear_time(self):
        body = b"".join(
            b"%d 0 obj\n<</Length 5>>\nstream\nabcde\nendobj\n" % n
            for n in range(10, 6010)
        )
        data = self.HEAD + body + self.TAIL
        with self.assertLogs("pdfreader", level=logging.WARNING):
            doc = open_pdf(data)
        # bytes searched for `endstream`: the length of the objects, not of the file each time
        spent = 4 * len(data) + (1 << 20) - doc.parser._recovery_budget
        self.assertLess(spent, 2 * len(data))
        self.assertIn(1, doc.trailer.xrefs[0].in_use)

    def test_unterminated_streams_cost_a_bounded_scan(self):
        # without the budget every one of these would search 64 KiB (no `endobj` follows):
        # the search is bounded in bytes, which is checked through the budget, not the clock
        body = b"1 0 obj\n<</Length 5>>\nstream\n" * 5000
        data = self.HEAD + body + self.TAIL
        parser = RegistryPDFParser(io.BytesIO(data), Registry(None))
        searched = []
        original = parser.buffer.find

        def counting_find(token, max_bytes=None):
            searched.append(max_bytes or 0)
            return original(token, max_bytes=max_bytes)

        parser.buffer.find = counting_find
        parser._recover_trailer(ParseException("test"))
        self.assertLess(sum(searched), 9 * len(data) + (3 << 20))

    def test_many_short_broken_streams_do_not_exhaust_the_budget(self):
        body = b"".join(
            b"%d 0 obj\n<</Length 999999>>\nstream\nabcde\nendstream\nendobj\n" % n
            for n in range(10, 3010)
        )
        xref = (
            b"4000 0 obj\n<</Type/XRef/Size 4001/Root 1 0 R/W[1 2 1]/Length 99999>>\n"
            b"stream\n\x01\x00\x09\x00\nendstream\nendobj\n"
        )
        # only the cross-reference stream dictionary names the root
        catalog = b"1 0 obj\n<</Pages 2 0 R>>\nendobj\n"
        head = b"%PDF-1.4\n2 0 obj\n<</Type/Pages/Kids[]/Count 0>>\nendobj\n"
        with self.assertLogs("pdfreader", level=logging.WARNING):
            doc = open_pdf(head + body + xref + catalog + b"startxref\n0\n%%EOF")
        self.assertEqual(doc.root.Pages.Type, "Pages")

    def test_good_objects_after_a_damaged_one_are_kept(self):
        data = self.HEAD + b"5 0 obj\n<</A [\n6 0 obj\n<<>>\nendobj\n" + self.TAIL
        self.assertIn(6, self.entries(data))

    def test_good_objects_after_damage_without_any_endobj(self):
        data = self.HEAD + b"5 0 obj\n<</A [\n" + b"".join(
            b"%d 0 obj\n<<>>\n" % n for n in range(6, 20)
        ) + self.TAIL
        self.assertIn(19, self.entries(data))

    def test_xref_stream_rows_move_an_object_into_an_object_stream(self):
        b = Builder()
        b.obj(1, b"<< /Type /Catalog /Pages 2 0 R >>")
        b.obj(2, b"<< /Type /Pages /Kids [] /Count 0 >>")
        b.obj(3, b"(old)")
        payload = b"3 0 (new)"
        b.obj(
            5,
            b"<< /Type /ObjStm /N 1 /First 4 /Length %d >>\nstream\n" % len(payload)
            + payload + b"\nendstream",
        )
        b.xref_stream(6, {3: (2, 5, 0), 5: (1, b.offsets[5], 0)}, b"/Size 7 /Root 1 0 R")
        data = b.finish(999999)
        with self.assertLogs("pdfreader", level=logging.WARNING):
            doc = open_pdf(data)
        self.assertEqual(bytes(doc.locate_object(3, 0)), b"new")

    def test_xref_stream_with_indirect_length_is_read_or_recovered(self):
        b = Builder()
        b.obj(1, b"<< /Type /Catalog /Pages 2 0 R >>")
        b.obj(2, b"<< /Type /Pages /Kids [] /Count 0 >>")
        offset = len(b.data)
        rows = b"\x01" + b.offsets[1].to_bytes(4, "big") + b"\x00\x00"
        b.raw(
            b"4 0 obj\n<< /Type /XRef /W [1 4 2] /Index [1 1] /Size 5 /Root 1 0 R /Length 5 0 R >>\n"
            b"stream\n" + rows + b"\nendstream\nendobj\n"
        )
        b.obj(5, b"%d" % len(rows))
        doc = open_pdf(b.finish(offset))
        self.assertEqual(doc.root.Type, "Catalog")

    def test_trailer_keyword_met_by_the_brute_force_scan(self):
        data = b"%PDF-1.4\n" + b"trailer\n<</Root 1 0 R /A [1 2]>>\n" * 3 + b"startxref\n0\n%%EOF"
        try:
            open_pdf(data)
        except ParseException:
            pass  # any PDFException, but no TypeError


class RecoveredSamplesTest(unittest.TestCase):
    """The sample files read the same with a missing ``startxref``."""

    SAMPLES = os.path.join(
        os.path.dirname(os.path.dirname(__file__)), "doc", "examples", "pdfs"
    )

    def test_samples_without_startxref_read_the_same(self):
        names = sorted(n for n in os.listdir(self.SAMPLES) if n.endswith(".pdf"))
        self.assertTrue(names)
        for name in names:
            with self.subTest(name=name):
                with open(os.path.join(self.SAMPLES, name), "rb") as source:
                    data = source.read()
                password = "qwerty" if name.startswith("encrypted") else ""
                marker = data.rfind(b"startxref")
                damaged = data[:marker] + b"startxrex" + data[marker + 9:]
                expected = PDFDocument(io.BytesIO(data), password=password)
                with self.assertLogs("pdfreader", level=logging.WARNING):
                    recovered = PDFDocument(io.BytesIO(damaged), password=password)
                self.assertEqual(
                    [p.Type for p in recovered.pages()],
                    [p.Type for p in expected.pages()],
                )
                self.assertEqual(recovered.metadata, expected.metadata)


if __name__ == "__main__":
    unittest.main()
