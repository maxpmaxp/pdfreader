"""Incrementally updated objects read as their newest revision, whatever was read first."""
import io
import itertools
import unittest

from . import CacheLimits, PDFDocument
from .viewer.test_glyph_diagnostics import _object, _stream

OLD = b"<< /Val 111 >>"
NEW = b"<< /Val 222 >>"
CATALOG = b"<< /Type /Catalog /Pages 2 0 R >>"
PAGES = b"<< /Type /Pages /Kids [] /Count 0 >>"


def _classic_table(entries, size):
    table = b"xref\n0 " + str(size).encode("ascii") + b"\n0000000000 65535 f \n"
    for number in range(1, size):
        offset, generation, kind = entries.get(number, (0, 0, b"f"))
        table += "{:010d} {:05d} ".format(offset, generation).encode("ascii") + kind + b" \n"
    return table


def incremental_classic(update=NEW, updated_gen=0, freed_before_update=False, trailing=b""):
    """Object 4 is rewritten by an appended section. Object 99 is never defined."""
    out = bytearray(b"%PDF-1.4\n")
    offsets = {}
    for number, body in ((1, CATALOG), (2, PAGES), (4, OLD)):
        offsets[number] = len(out)
        out += _object(number, body)
    first = len(out)
    entries = {n: (offset, 0, b"n") for n, offset in offsets.items()}
    out += _classic_table(entries, 5)
    out += b"trailer\n<< /Size 5 /Root 1 0 R >>\n"
    start = first
    if freed_before_update:
        # a second revision frees object 4, a third one defines it again
        start = len(out)
        out += b"xref\n4 1\n0000000000 00001 f \n"
        out += "trailer\n<< /Size 5 /Root 1 0 R /Prev {} >>\n".format(first).encode("ascii")
    new_offset = len(out)
    number = 4
    out += (
        str(number).encode("ascii") + " {} obj\n".format(updated_gen).encode("ascii")
        + update + b"\nendobj\n"
    )
    out += trailing
    section = len(out)
    out += b"xref\n4 1\n" + "{:010d} {:05d} n \n".format(new_offset, updated_gen).encode("ascii")
    out += "trailer\n<< /Size 5 /Root 1 0 R /Prev {} >>\n".format(start).encode("ascii")
    out += b"startxref\n" + str(section).encode("ascii") + b"\n%%EOF\n"
    return bytes(out)


def incremental_xref_stream(update=NEW):
    out = bytearray(b"%PDF-1.5\n")
    offsets = {}
    for number, body in ((1, CATALOG), (2, PAGES), (4, OLD)):
        offsets[number] = len(out)
        out += _object(number, body)

    first = len(out)
    rows = [offsets[1], offsets[2], first, offsets[4]]
    out += _object(3, _stream(
        b"\x00\x00\x00\x00\x00\xff" + b"".join(
            b"\x01" + offset.to_bytes(4, "big") + b"\x00" for offset in rows
        ),
        prefix=b"/Type /XRef /Size 5 /W [1 4 1] /Index [0 5] /Root 1 0 R",
    ))
    new_offset = len(out)
    out += _object(4, update)
    second = len(out)
    out += _object(6, _stream(
        b"\x01" + new_offset.to_bytes(4, "big") + b"\x00"
        + b"\x01" + second.to_bytes(4, "big") + b"\x00",
        prefix="/Type /XRef /Size 7 /W [1 4 1] /Index [4 1 6 1] /Root 1 0 R /Prev {}".format(first).encode("ascii"),
    ))
    out += b"startxref\n" + str(second).encode("ascii") + b"\n%%EOF\n"
    return bytes(out)


def read_val(document, number, generation=0):
    return document.locate_object(number, generation)["Val"]


class ObjectRevisionTests(unittest.TestCase):

    def check_all_orders(self, data, expected, generation=0):
        accesses = {
            "dangling": lambda doc: doc.locate_object(99, 0),
            "object": lambda doc: read_val(doc, 4, generation),
        }
        for order in itertools.permutations(accesses):
            document = PDFDocument(io.BytesIO(data))
            results = [accesses[name](document) for name in order]
            by_name = dict(zip(order, results))
            self.assertEqual(expected, by_name["object"], order)
            # reading again later does not change the answer either
            self.assertEqual(expected, read_val(document, 4, generation), order)

    def test_dangling_reference_before_updated_object_classic(self):
        self.check_all_orders(incremental_classic(), 222)

    def test_dangling_reference_before_updated_object_xref_stream(self):
        self.check_all_orders(incremental_xref_stream(), 222)

    def test_dangling_reference_before_object_freed_and_redefined(self):
        data = incremental_classic(updated_gen=1, freed_before_update=True)
        self.check_all_orders(data, 222, generation=1)

    def test_updated_stream_with_unresolvable_length_reads_new_revision(self):
        # the xref-effective load of object 4 needs /Length, which starts the scan
        # that meets the old copy of object 4 while the load is still in flight
        for length, trailing in ((b"99 0 R", b""), (b"7 0 R", b"7 0 obj\n4\nendobj\n")):
            update = b"<< /Val 222 /Length " + length + b" >>\nstream\nabcd\nendstream"
            data = incremental_classic(update=update, trailing=trailing)
            self.check_all_orders(data, 222)

    def test_bounded_cache_gives_the_same_answer(self):
        data = incremental_classic()
        document = PDFDocument(io.BytesIO(data), cache_limits=CacheLimits(registry_objects=8))
        document.locate_object(99, 0)
        self.assertEqual(222, read_val(document, 4))

    def test_scan_still_recovers_object_when_the_xref_entry_is_unusable(self):
        data = incremental_classic()
        # the entry of object 4 points into the middle of nowhere
        offset = data.index(b"4 0 obj\n<< /Val 222")
        broken = data.replace(
            "{:010d} 00000 n".format(offset).encode("ascii"), b"0000000009 00000 n"
        )
        self.assertNotEqual(data, broken)
        document = PDFDocument(io.BytesIO(broken))
        self.assertIn(read_val(document, 4), (111, 222))


if __name__ == "__main__":
    unittest.main()
