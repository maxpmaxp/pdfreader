"""Deterministic PDF fixtures used only by the benchmark harness."""

from collections import OrderedDict

try:
    from benchmarks.ccitt_encoder import encode_group4, synthetic_text_page
except ImportError:
    from ccitt_encoder import encode_group4, synthetic_text_page


LARGE_STREAM_BYTES = 2 * 1024 * 1024
XREF_OBJECTS = 20000
PAGE_TREE_DEPTH = 48
PAGE_TREE_PAGES = 128
NAVIGATION_PAGE_TREE_LEAVES = 16
NAVIGATION_PAGE_TREE_PAGES = 256
OBJECT_STREAM_OBJECTS = 256
RESOURCE_FONT_OBJECTS = 48
RESOURCE_XOBJECT_OBJECTS = 48
CCITT_IMAGE_WIDTH = 1240
CCITT_IMAGE_HEIGHT = 1754
CCITT_IMAGE_OBJECT = 5


def _object(number, body):
    return (
        str(number).encode("ascii")
        + b" 0 obj\n"
        + body
        + b"\nendobj\n"
    )


def _direct_pdf(objects, root=1, version=b"1.4"):
    data = bytearray(b"%PDF-" + version + b"\n%\xe2\xe3\xcf\xd3\n")
    offsets = {}
    for number, body in objects.items():
        offsets[number] = len(data)
        data.extend(_object(number, body))

    xref_offset = len(data)
    size = max(objects) + 1
    data.extend(b"xref\n0 " + str(size).encode("ascii") + b"\n")
    data.extend(b"0000000000 65535 f \n")
    for number in range(1, size):
        if number in offsets:
            entry = "{:010d} 00000 n \n".format(offsets[number])
        else:
            entry = "0000000000 00000 f \n"
        data.extend(entry.encode("ascii"))
    data.extend(
        b"trailer\n<< /Size "
        + str(size).encode("ascii")
        + b" /Root "
        + str(root).encode("ascii")
        + b" 0 R >>\nstartxref\n"
        + str(xref_offset).encode("ascii")
        + b"\n%%EOF\n"
    )
    return bytes(data)


def _stream(body, prefix=b""):
    return (
        b"<< "
        + prefix
        + b" /Length "
        + str(len(body)).encode("ascii")
        + b" >>\nstream\n"
        + body
        + b"\nendstream"
    )


def xref_heavy_pdf():
    objects = OrderedDict()
    objects[1] = b"<< /Type /Catalog /Pages 2 0 R >>"
    objects[2] = b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>"
    objects[3] = (
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Resources << >> /Contents 4 0 R >>"
    )
    objects[4] = b"<< /Length 0 >>\nstream\n\nendstream"
    for number in range(5, XREF_OBJECTS + 1):
        objects[number] = b"null"
    return _direct_pdf(objects)


def large_stream_pdf():
    line = b"% deterministic large stream padding\n"
    repetitions = (LARGE_STREAM_BYTES // len(line)) + 1
    stream = (line * repetitions)[:LARGE_STREAM_BYTES]
    objects = OrderedDict()
    objects[1] = b"<< /Type /Catalog /Pages 2 0 R >>"
    objects[2] = b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>"
    objects[3] = (
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Resources << >> /Contents 4 0 R >>"
    )
    objects[4] = (
        b"<< /Length "
        + str(len(stream)).encode("ascii")
        + b" >>\nstream\n"
        + stream
        + b"\nendstream"
    )
    return _direct_pdf(objects)


def deep_page_tree_pdf():
    objects = OrderedDict()
    objects[1] = b"<< /Type /Catalog /Pages 2 0 R >>"

    leaf_node = 2 + PAGE_TREE_DEPTH
    for depth in range(PAGE_TREE_DEPTH):
        number = 2 + depth
        child = number + 1
        parent = (
            b""
            if number == 2
            else b" /Parent " + str(number - 1).encode("ascii") + b" 0 R"
        )
        objects[number] = (
            b"<< /Type /Pages"
            + parent
            + b" /Kids ["
            + str(child).encode("ascii")
            + b" 0 R] /Count "
            + str(PAGE_TREE_PAGES).encode("ascii")
            + b" >>"
        )

    first_page = leaf_node + 1
    content_object = first_page + PAGE_TREE_PAGES
    kids = b" ".join(
        str(number).encode("ascii") + b" 0 R"
        for number in range(first_page, content_object)
    )
    objects[leaf_node] = (
        b"<< /Type /Pages /Parent "
        + str(leaf_node - 1).encode("ascii")
        + b" 0 R /Kids ["
        + kids
        + b"] /Count "
        + str(PAGE_TREE_PAGES).encode("ascii")
        + b" >>"
    )
    for index, number in enumerate(range(first_page, content_object), 1):
        objects[number] = (
            b"<< /Type /Page /Parent "
            + str(leaf_node).encode("ascii")
            + b" 0 R /MediaBox [0 0 612 792] /Resources << >> /Contents "
            + str(content_object).encode("ascii")
            + b" 0 R /BenchmarkPage "
            + str(index).encode("ascii")
            + b" >>"
        )
    objects[content_object] = b"<< /Length 0 >>\nstream\n\nendstream"
    return _direct_pdf(objects)


def navigation_page_tree_pdf():
    objects = OrderedDict()
    objects[1] = b"<< /Type /Catalog /Pages 2 0 R >>"

    branch_node = 2 + PAGE_TREE_DEPTH
    for depth in range(PAGE_TREE_DEPTH):
        number = 2 + depth
        child = number + 1
        parent = (
            b""
            if number == 2
            else b" /Parent " + str(number - 1).encode("ascii") + b" 0 R"
        )
        objects[number] = (
            b"<< /Type /Pages"
            + parent
            + b" /Kids ["
            + str(child).encode("ascii")
            + b" 0 R] /Count "
            + str(NAVIGATION_PAGE_TREE_PAGES).encode("ascii")
            + b" >>"
        )

    first_leaf = branch_node + 1
    first_page = first_leaf + NAVIGATION_PAGE_TREE_LEAVES
    content_object = first_page + NAVIGATION_PAGE_TREE_PAGES
    leaf_kids = b" ".join(
        str(number).encode("ascii") + b" 0 R"
        for number in range(first_leaf, first_page)
    )
    objects[branch_node] = (
        b"<< /Type /Pages /Parent "
        + str(branch_node - 1).encode("ascii")
        + b" 0 R /Kids ["
        + leaf_kids
        + b"] /Count "
        + str(NAVIGATION_PAGE_TREE_PAGES).encode("ascii")
        + b" >>"
    )
    pages_per_leaf = (
        NAVIGATION_PAGE_TREE_PAGES // NAVIGATION_PAGE_TREE_LEAVES
    )
    for leaf_index, leaf_number in enumerate(range(first_leaf, first_page)):
        page_start = first_page + leaf_index * pages_per_leaf
        page_end = page_start + pages_per_leaf
        page_kids = b" ".join(
            str(number).encode("ascii") + b" 0 R"
            for number in range(page_start, page_end)
        )
        objects[leaf_number] = (
            b"<< /Type /Pages /Parent "
            + str(branch_node).encode("ascii")
            + b" 0 R /Kids ["
            + page_kids
            + b"] /Count "
            + str(pages_per_leaf).encode("ascii")
            + b" >>"
        )
        for number in range(page_start, page_end):
            index = number - first_page + 1
            objects[number] = (
                b"<< /Type /Page /Parent "
                + str(leaf_number).encode("ascii")
                + b" 0 R /MediaBox [0 0 612 792] /Resources << >> /Contents "
                + str(content_object).encode("ascii")
                + b" 0 R /BenchmarkPage "
                + str(index).encode("ascii")
                + b" >>"
            )
    objects[content_object] = b"<< /Length 0 >>\nstream\n\nendstream"
    return _direct_pdf(objects)


def _xref_row(entry_type, field_two, field_three):
    return bytes((entry_type,)) + field_two.to_bytes(4, "big") + field_three.to_bytes(2, "big")


def object_stream_pdf():
    compressed_numbers = list(range(10, 10 + OBJECT_STREAM_OBJECTS))
    bodies = [
        (
            b"<< /Ordinal "
            + str(number).encode("ascii")
            + b" /Payload (generated-"
            + str(number).encode("ascii")
            + b") >>"
        )
        for number in compressed_numbers
    ]
    offsets = []
    body = bytearray()
    for item in bodies:
        offsets.append(len(body))
        body.extend(item + b" ")
    header = b" ".join(
        str(number).encode("ascii") + b" " + str(offset).encode("ascii")
        for number, offset in zip(compressed_numbers, offsets)
    ) + b" "
    object_stream = header + bytes(body)

    direct_objects = OrderedDict()
    direct_objects[1] = (
        b"<< /Type /Catalog /Pages 2 0 R /ObjectStream 5 0 R "
        b"/Generated [10 0 R 137 0 R 265 0 R] >>"
    )
    direct_objects[2] = b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>"
    direct_objects[3] = (
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Resources << >> /Contents 4 0 R >>"
    )
    direct_objects[4] = b"<< /Length 0 >>\nstream\n\nendstream"
    direct_objects[5] = (
        b"<< /Type /ObjStm /N "
        + str(OBJECT_STREAM_OBJECTS).encode("ascii")
        + b" /First "
        + str(len(header)).encode("ascii")
        + b" /Length "
        + str(len(object_stream)).encode("ascii")
        + b" >>\nstream\n"
        + object_stream
        + b"\nendstream"
    )

    data = bytearray(b"%PDF-1.5\n%\xe2\xe3\xcf\xd3\n")
    direct_offsets = {}
    for number, item in direct_objects.items():
        direct_offsets[number] = len(data)
        data.extend(_object(number, item))

    xref_number = 6
    xref_offset = len(data)
    size = compressed_numbers[-1] + 1
    rows = bytearray()
    for number in range(size):
        if number == 0:
            rows.extend(_xref_row(0, 0, 65535))
        elif number == xref_number:
            rows.extend(_xref_row(1, xref_offset, 0))
        elif number in direct_offsets:
            rows.extend(_xref_row(1, direct_offsets[number], 0))
        elif number in compressed_numbers:
            rows.extend(_xref_row(2, 5, number - compressed_numbers[0]))
        else:
            rows.extend(_xref_row(0, 0, 0))

    xref_dictionary = (
        b"<< /Type /XRef /Size "
        + str(size).encode("ascii")
        + b" /Root 1 0 R /W [1 4 2] /Index [0 "
        + str(size).encode("ascii")
        + b"] /Length "
        + str(len(rows)).encode("ascii")
        + b" >>\nstream\n"
        + bytes(rows)
        + b"\nendstream"
    )
    data.extend(_object(xref_number, xref_dictionary))
    data.extend(
        b"startxref\n"
        + str(xref_offset).encode("ascii")
        + b"\n%%EOF\n"
    )
    return bytes(data)


def selective_resource_pdf():
    """One used font plus many unused named resources."""
    objects = OrderedDict()
    objects[1] = b"<< /Type /Catalog /Pages 2 0 R >>"
    objects[2] = b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>"

    fonts = b" ".join(
        b"/F" + str(index).encode("ascii") + b" "
        + str(10 + index).encode("ascii") + b" 0 R"
        for index in range(RESOURCE_FONT_OBJECTS)
    )
    xobjects = b" ".join(
        b"/Im" + str(index).encode("ascii") + b" "
        + str(10 + RESOURCE_FONT_OBJECTS + index).encode("ascii")
        + b" 0 R"
        for index in range(RESOURCE_XOBJECT_OBJECTS)
    )
    resources = (
        b"<< /Font << " + fonts + b" >> /XObject << " + xobjects + b" >> >>"
    )
    objects[3] = (
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 100 100] "
        + b"/Resources " + resources + b" /Contents 4 0 R >>"
    )
    objects[4] = _stream(b"BT /F0 12 Tf (resource benchmark) Tj ET")
    for index in range(RESOURCE_FONT_OBJECTS):
        objects[10 + index] = (
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"
        )
    for index in range(RESOURCE_XOBJECT_OBJECTS):
        objects[10 + RESOURCE_FONT_OBJECTS + index] = _stream(
            b"\x00",
            prefix=(
                b"/Type /XObject /Subtype /Image /Width 1 /Height 1 "
                b"/ColorSpace /DeviceGray /BitsPerComponent 8"
            ),
        )
    return _direct_pdf(objects)


def ccitt_group4_pdf():
    """A page with one deterministic Group 4 image (an A4 scan at 150 dpi)."""
    width, height = CCITT_IMAGE_WIDTH, CCITT_IMAGE_HEIGHT
    rows = synthetic_text_page(width, height, seed=5)
    coded = encode_group4(rows, width)
    objects = OrderedDict()
    objects[1] = b"<< /Type /Catalog /Pages 2 0 R >>"
    objects[2] = b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>"
    objects[3] = (
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] "
        b"/Resources << /XObject << /Im0 5 0 R >> >> /Contents 4 0 R >>"
    )
    objects[4] = _stream(b"q 595 0 0 842 0 0 cm /Im0 Do Q")
    objects[CCITT_IMAGE_OBJECT] = _stream(
        coded,
        prefix=(
            b"/Type /XObject /Subtype /Image /Width "
            + str(width).encode("ascii")
            + b" /Height "
            + str(height).encode("ascii")
            + b" /ColorSpace /DeviceGray /BitsPerComponent 1"
            b" /Filter /CCITTFaxDecode /DecodeParms << /K -1 /Columns "
            + str(width).encode("ascii")
            + b" /Rows "
            + str(height).encode("ascii")
            + b" >>"
        ),
    )
    return _direct_pdf(objects)


FIXTURES = OrderedDict(
    (
        ("generated-xref-heavy.pdf", xref_heavy_pdf),
        ("generated-large-stream.pdf", large_stream_pdf),
        ("generated-deep-page-tree.pdf", deep_page_tree_pdf),
        ("generated-navigation-page-tree.pdf", navigation_page_tree_pdf),
        ("generated-object-stream.pdf", object_stream_pdf),
        ("generated-selective-resources.pdf", selective_resource_pdf),
        ("generated-ccitt-group4.pdf", ccitt_group4_pdf),
    )
)


def fixture_bytes(name):
    return FIXTURES[name]()
