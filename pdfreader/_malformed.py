"""A small deterministic generator of synthetic well-formed and malformed PDFs.

Private test support, shared by the regression tests, the fuzz seed corpus and
the benchmarks instead of one-off builders in each test. Every case is built
from literal bytes and pure arithmetic: the same call returns the same bytes
on every run, with no randomness, clock, file or network access, and no data
from any real document. The names below are fictional.

``build_pdf`` writes a valid single-page file with a correct cross-reference
table; the other functions damage one thing at a time. ``cases()`` lists the
named, small variants that the tests and the fuzz seeds iterate over.
"""
import zlib
from collections import OrderedDict

HEADER = b"%PDF-1.7\n"
PAGE_CONTENT = b"BT /F1 12 Tf 72 720 Td (Synthetic sample page) Tj ET"


def stream_object(data, entries=b""):
    """Body of a stream object whose /Length is correct."""
    return (b"<< /Length " + str(len(data)).encode("ascii") + b" " + entries
            + b" >>\nstream\n" + data + b"\nendstream")


def default_objects(content=PAGE_CONTENT):
    """The objects of a valid one-page document, keyed by object number."""
    objects = OrderedDict()
    objects[1] = b"<< /Type /Catalog /Pages 2 0 R >>"
    objects[2] = b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>"
    objects[3] = (b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 200 200] "
                  b"/Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>")
    objects[4] = stream_object(content)
    objects[5] = b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"
    return objects


def build_pdf(objects=None, xref=True, startxref=None, trailer_extra=b"",
              prev=None, tail=b"%%EOF\n", header=HEADER, unlisted=()):
    """Serialise ``{number: body}`` as a PDF with a classic cross-reference table.

    :param xref: write the table and trailer (``False`` leaves them out)
    :param startxref: value written after ``startxref`` (default: the real offset)
    :param trailer_extra: extra bytes inside the trailer dictionary
    :param prev: ``/Prev`` offset of the trailer
    :param unlisted: numbers of objects (the highest ones) that are written but
        missing from the table, so that a lookup has to scan for them
    :param tail: bytes written after the ``startxref`` offset
    """
    objects = default_objects() if objects is None else objects
    out = bytearray(header)
    offsets = {}
    for number, body in objects.items():
        offsets[number] = len(out)
        out += str(number).encode("ascii") + b" 0 obj\n" + body + b"\nendobj\n"
    if not xref:
        return bytes(out)
    position = len(out)
    size = max(number for number in offsets if number not in unlisted) + 1
    out += b"xref\n0 " + str(size).encode("ascii") + b"\n0000000000 65535 f \n"
    for number in range(1, size):
        if number in offsets and number not in unlisted:
            out += "{:010d} 00000 n \n".format(offsets[number]).encode("ascii")
        else:
            out += b"0000000000 00000 f \n"
    out += b"trailer\n<< /Size " + str(size).encode("ascii") + b" /Root 1 0 R "
    if prev is not None:
        out += b"/Prev " + str(prev).encode("ascii") + b" "
    out += trailer_extra + b" >>\nstartxref\n"
    out += str(position if startxref is None else startxref).encode("ascii") + b"\n"
    return bytes(out + tail)


def incremental_updates(count):
    """A valid file followed by ``count`` incremental updates (a ``/Prev`` chain)."""
    data = build_pdf()
    previous = int(data[data.rindex(b"startxref") + 10:].split()[0])
    for _ in range(count):
        position = len(data)
        data += (b"xref\n0 1\n0000000000 65535 f \ntrailer\n<< /Size 6 /Root 1 0 R /Prev "
                 + str(previous).encode("ascii") + b" >>\nstartxref\n"
                 + str(position).encode("ascii") + b"\n%%EOF\n")
        previous = position
    return data


def many_objects(count):
    """``count`` small unreferenced objects and no cross-reference data (needs a scan)."""
    objects = default_objects()
    for number in range(6, 6 + count):
        objects[number] = b"null"
    return build_pdf(objects, xref=False)


def nested(opening, closing, depth, leaf=b"1"):
    return opening * depth + leaf + closing * depth


def nested_page(opening, closing, depth):
    """A page whose /Annots-like entry holds a value nested ``depth`` levels deep."""
    objects = default_objects()
    objects[3] = objects[3][:-3] + b" /X " + nested(opening, closing, depth) + b" >>"
    return build_pdf(objects)


def flate_bomb(size):
    """A page content stream of ``size`` zero bytes, Flate-compressed (a decompression bomb)."""
    objects = default_objects()
    packed = zlib.compress(b"\0" * size, 9)
    objects[4] = stream_object(packed, b"/Filter /FlateDecode")
    return build_pdf(objects)


def page_tree_cycle():
    objects = default_objects()
    objects[2] = b"<< /Type /Pages /Kids [2 0 R 3 0 R] /Count 2 >>"
    return build_pdf(objects)


def wrong_length():
    objects = default_objects()
    objects[4] = b"<< /Length 99999 >>\nstream\n" + PAGE_CONTENT + b"\nendstream"
    return build_pdf(objects)


def length_object_ahead():
    objects = default_objects()
    objects[4] = (b"<< /Length 6 0 R >>\nstream\n" + PAGE_CONTENT + b"\nendstream")
    objects[6] = str(len(PAGE_CONTENT)).encode("ascii")
    return build_pdf(objects)


def missing_endstream():
    objects = default_objects()
    objects[4] = b"<< /Length 5 >>\nstream\n" + PAGE_CONTENT
    return build_pdf(objects)


def huge_declared_size():
    return build_pdf(trailer_extra=b"/Size 99999999999999")


def cases():
    """Small named variants: ``[(name, bytes)]``, valid files first.

    Every entry must open or raise a ``PDFException``; none may hang or exhaust
    memory. Sizes are small so the whole list runs in well under a second.
    """
    good = build_pdf()
    return [
        ("valid", good),
        ("valid-incremental-updates", incremental_updates(3)),
        ("no-xref-no-trailer", build_pdf(xref=False)),
        ("truncated-in-body", good[:len(good) // 2]),
        ("truncated-in-xref", good[:good.rindex(b"trailer")]),
        ("startxref-wrong", build_pdf(startxref=3)),
        ("startxref-out-of-range", build_pdf(startxref=10 ** 12)),
        ("startxref-negative", build_pdf(startxref=b"-5")),
        ("no-startxref", good[:good.rindex(b"startxref")]),
        ("prev-loop", _prev_loop()),
        ("prev-chain-200", incremental_updates(200)),
        ("many-objects-300", many_objects(300)),
        ("nested-arrays-50", nested_page(b"[", b"]", 50)),
        ("nested-arrays-500", nested_page(b"[", b"]", 500)),
        ("nested-dicts-500", nested_page(b"<</A ", b">>", 500)),
        ("nested-strings-500", nested_page(b"(", b")", 500)),
        ("unclosed-nesting-500", nested_page(b"[", b"", 500)),
        ("flate-bomb-4mib", flate_bomb(4 * 1024 * 1024)),
        ("page-tree-cycle", page_tree_cycle()),
        ("wrong-stream-length", wrong_length()),
        ("length-object-ahead", length_object_ahead()),
        ("missing-endstream", missing_endstream()),
        ("huge-declared-size", huge_declared_size()),
        ("not-a-pdf", b"<html><body>not a PDF</body></html>"),
        ("header-only", HEADER),
    ]


def _prev_loop():
    data = build_pdf()
    position = int(data[data.rindex(b"startxref") + 10:].split()[0])
    return build_pdf(prev=position)
