"""Alderbrook Community Library annual report: the pdfreader tutorial sample.

Story: a short, fictional annual report of an invented town library (letter
from the director, a table of figures, programmes, events, a scanned pledge
form, signage icons, finances, thanks and contacts). Every organisation,
person, place and number in it is invented; contact details use example.org.

Corner cases covered (and why they matter)
------------------------------------------
* Cross-reference *stream* (PDF 1.6) with ``/W [1 4 2]`` and PNG "Up"
  predictor rows (``/Predictor 12``), containing free (type 0), in-use
  (type 1) and compressed (type 2) entries.  Issues/PRs: #109 (predictor
  handling, regression coverage in #162), #70 (xref-stream parsing) and
  commit faea812 (xref parsing speed-up).
* Three object streams (``/Type /ObjStm``) holding the catalog, the page tree,
  fonts, annotations and outline items; a few plain dictionaries stay
  uncompressed so lookups use both xref entry types.  Issues: #56, #64, #88.
* A multi-level page tree (root -> two intermediate nodes -> a nested node ->
  pages, 12 pages in total) with ``/Resources`` and ``/MediaBox`` inherited
  from ancestors, and one page overriding the inherited resources.  Issues:
  #168 (progressive page-tree index), #202 (persistent indexes).
* Inline images (``BI``/``ID``/``EI``) with abbreviated dictionary keys and
  several colour spaces and filter chains: image masks through ``[/A85 /RL]``
  (page 5); a binary CCITT Group 4 mask written with full key names and a bare
  ``/DecodeParms`` dictionary (page 5); a whole-page scan through
  ``/F [/A85 /CCF] /DP [null <<...>>]`` (page 8); and on page 9 RGB + ``/Fl``,
  Gray, Indexed + ``/AHx`` and CMYK images, the gray one holding `` EI ``
  inside its binary data.  Issues: #23 (BI/EI parsing), #170 (``EI`` inside
  binary inline-image data), #55 (extracting images), commits da85a65
  ("inline_images() added") and 678127f ("tutorial examples added").
* Form XObjects: a letterhead footer (``Fm1``) drawn on every page that nests
  a second form (``Fm2``), both reached through inherited resources.
* Text in standard fonts (Helvetica, Helvetica-Bold, Times-Roman, Courier)
  with WinAnsi encoding, ``Tj`` and ``TJ`` operators, a letter-spaced heading
  whose characters are separate string fragments (page 7), and a Courier font
  with a Flate-encoded ``/ToUnicode`` CMap (page 10).
* Catalog with XMP ``/Metadata``, ``/Outlines`` (bookmarks), FreeText and Link
  annotations (pages 6 and 12) and an ``/Info`` dictionary with dates.

Consumers
---------
README.rst, doc/index.rst, doc/tutorial.rst, doc/images.rst, doc/streaming.rst,
doc/cli.rst, doc/examples/extract_cmap.rst, extract_image.rst and
navigate_objects.rst, pdfreader/parsers/test_xref.py, pdfreader/test_cli.py,
pdfreader/viewer/test_annotations.py, test_bounded_cache.py and
test_streaming.py, and the benchmarks (benchmarks/run.py, compare.py,
repeat_open.py, expected.json and the benchmarks workflow).

The two CCITT Group 4 bitmaps are generated from the procedural bitmaps below
and stored as base64 constants so that the output does not depend on any image
library; ``_encode_g4_with_pillow`` regenerates them (development only).
"""
import base64
import textwrap

from .writer import PDFBuilder, flate

OUTPUT = "doc/examples/pdfs/library-annual-report.pdf"

NAME = "Alderbrook Community Library"
FOOTER = NAME + " - Annual Report 2025 - example.org"

_LOGO_W, _LOGO_H = 64, 48
_FAX_W, _FAX_H = 408, 528


# --------------------------------------------------------------------------
# procedural bitmaps (1 = black ink)
# --------------------------------------------------------------------------
def _blank(width, height):
    return [[0] * width for _ in range(height)]


def _rect(bitmap, x0, y0, x1, y1, value=1):
    for y in range(max(y0, 0), min(y1, len(bitmap))):
        row = bitmap[y]
        for x in range(max(x0, 0), min(x1, len(row))):
            row[x] = value


def _frame(bitmap, x0, y0, x1, y1, t=1):
    _rect(bitmap, x0, y0, x1, y0 + t)
    _rect(bitmap, x0, y1 - t, x1, y1)
    _rect(bitmap, x0, y0, x0 + t, y1)
    _rect(bitmap, x1 - t, y0, x1, y1)


def _line(bitmap, x0, y0, x1, y1):
    dx, dy = abs(x1 - x0), -abs(y1 - y0)
    sx = 1 if x0 < x1 else -1
    sy = 1 if y0 < y1 else -1
    err = dx + dy
    while True:
        _rect(bitmap, x0, y0, x0 + 2, y0 + 2)
        if x0 == x1 and y0 == y1:
            break
        e2 = 2 * err
        if e2 >= dy:
            err += dy
            x0 += sx
        if e2 <= dx:
            err += dx
            y0 += sy


def logo_bitmap():
    """An open book with three text lines on each page."""
    bm = _blank(_LOGO_W, _LOGO_H)
    _frame(bm, 2, 6, 62, 42, 2)
    _rect(bm, 31, 6, 33, 42)
    for y in (14, 20, 26, 32):
        _rect(bm, 8, y, 27, y + 2)
        _rect(bm, 37, y, 56, y + 2)
    return bm


def fax_bitmap():
    """A scanned pledge form: title bar, ruled fields, boxes and a signature."""
    bm = _blank(_FAX_W, _FAX_H)
    _rect(bm, 24, 20, 384, 52)                       # title bar
    _rect(bm, 24, 60, 200, 66)                       # sub-title
    seed = 7
    for row in range(8):                             # fields with scribbles
        y = 100 + row * 40
        _rect(bm, 24, y + 22, 384, y + 24)           # field rule
        _rect(bm, 24, y, 24 + 50 + 9 * row, y + 8)   # field label
        x = 150
        for _ in range(9):
            seed = (seed * 1103515245 + 12345) & 0x7FFFFFFF
            width = 6 + seed % 22
            _rect(bm, x, y + 4, x + width, y + 18)
            x += width + 6 + (seed >> 8) % 7
    for index in range(4):                           # check boxes
        left = 40 + index * 90
        _frame(bm, left, 430, left + 18, 448, 2)
        if index % 2 == 0:
            _line(bm, left + 3, 433, left + 15, 445)
            _line(bm, left + 15, 433, left + 3, 445)
    _line(bm, 40, 500, 90, 480)                      # signature
    _line(bm, 90, 480, 130, 505)
    _line(bm, 130, 505, 190, 478)
    _rect(bm, 30, 508, 260, 510)
    _frame(bm, 8, 8, _FAX_W - 8, _FAX_H - 8, 2)      # page border
    return bm


def _pack_rows(bitmap):
    out = bytearray()
    for row in bitmap:
        padded = row + [0] * (-len(row) % 8)
        for i in range(0, len(padded), 8):
            byte = 0
            for bit in padded[i:i + 8]:
                byte = (byte << 1) | bit
            out.append(byte)
    return bytes(out)


def _encode_g4_with_pillow(bitmap):
    """Development helper: CCITT Group 4 bytes of ``bitmap`` via Pillow."""
    import io
    from PIL import Image
    height, width = len(bitmap), len(bitmap[0])
    packed = _pack_rows(bitmap)
    image = Image.frombytes("1", (width, height), packed)
    buffer = io.BytesIO()
    image.save(buffer, format="TIFF", compression="group4")
    buffer.seek(0)
    tiff = Image.open(buffer)
    offset, count = tiff.tag_v2[273][0], tiff.tag_v2[279][0]
    return buffer.getvalue()[offset:offset + count]


# CCITT Group 4 data (regenerate with _encode_g4_with_pillow).
_LOGO_G4_B64 = """
/LgWfOkOk//////5sM+bDP//44////5sM+bDP//44////5sM+bDP//44////5sM+bDP//44/////
/8R+P4AIAIA=
"""
_FAX_G4_B64 = """
/zMDQX5ze////////50AzBs/////////////////////////////////////H//////zoGQDJ///
///4////////////////////////////50BS////87IDKJxlALlAZZIAgoEKBT4UkA//////////
///+P/////////////////////////////////////+IiIiIj///nQDMGz/8f////////////86A
V////+dwISCPgwZkThsJwczBQaBD4GP////////////8f///////////////////////////////
//////8RERERH///OgGYNn/4/////////////50A9////+VsMooEMw5IGfFMwpOKaAYPA3//////
///////x//////////////////////////////////////xEREREf//86AZg2f/j////////////
/nQDwT////ypBlk4FzwZZQEMxDwc0BQfDKMwY/////////////x/////////////////////////
/////////////xEREREf//86AZg2f/j/////////////nQDwb////+SkUkAYPhD4GDMHJw2FAZRO
Gw+GZ///////////+P//////////////////////////////////4iIiIiRL///OgGYNn/4/////
////////50A8Gn////yNAwZhzwYMw0FAZZQEPBnNA0EgL/////////////j/////////////////
/////////////////////iIiIiI///50AzBs//H/////////////OgHg2f///+QYZR4MGgZRmGWS
AXPgYMwczDBmGj///////////8f//////////////////////////////////xEREREk///86AZg
2f/j/////////////nQDwZf////IYKCcjQME4ZRQGCcHNAYJAc8Cf////////////4//////////
////////////////////////////4iIiIiP//+dAMwbP/x/////////////////////8gYEHcwIO
5gQdzAj//+fTPpn0z6f5H1/I+v/7X+1/+2v7a//bQIj/7aBEf/+2l/tpf/2K/2K//tf7X/////+n
/p//0Z3/ozv/+k3/pN//0mP9Jj/+k/6T/+I44jj///ERH////////////////////////8yVL4X5
3rBBfCDCC+CJDsEF8IIMMIL4IEwwgXwgg2EF8ECDDCC+EE2CC+CBBhhBfCCYYQL4IEGwgvhBBhgg
vggTYQXwggwwgXwQJhhBfCCDYQXwQIMMEF8IJsIL4IEGGEC+EEwwgvhAg2CC/CDDCC+LYQL4YYQX
2GEF8MQvhhfH5EBkhrf/j//////x+P+ACACA
"""


def _b64(text):
    return base64.b64decode("".join(text.split()))


# --------------------------------------------------------------------------
# content stream helpers
# --------------------------------------------------------------------------
def _esc(text):
    data = text.encode("cp1252")
    return (data.replace(b"\\", b"\\\\").replace(b"(", b"\\(")
            .replace(b")", b"\\)"))


class Content(object):
    def __init__(self):
        self.parts = []

    def raw(self, data):
        self.parts.append(data if isinstance(data, bytes) else data.encode("latin-1"))

    def text(self, x, y, font, size, text, kern=False):
        self.raw(b"BT /%s %s Tf %s %s Td " % (font.encode(), _n(size), _n(x), _n(y)))
        if kern and len(text) > 2:
            self.raw(b"[(" + _esc(text[0]) + b") 60 (" + _esc(text[1:]) + b")] TJ ET\n")
        else:
            self.raw(b"(" + _esc(text) + b") Tj ET\n")

    def spaced(self, x, y, font, size, text, tracking=0.14):
        """Letter-spaced capitals: one ``Tj`` per character."""
        widths = {"I": .28, " ": .28, "L": .61, "T": .61, "E": .67, "S": .67,
                  "O": .78, "G": .78, "C": .72, "N": .72, "A": .72}
        self.raw(b"BT /%s %s Tf %s %s Td\n" % (font.encode(), _n(size), _n(x), _n(y)))
        for ch in text:
            step = round(size * (widths.get(ch, .7) + tracking), 2)
            self.raw(b"(" + _esc(ch) + b") Tj %s 0 Td\n" % _n(step))
        self.raw(b"ET\n")

    def paragraph(self, x, y, font, size, text, width_chars, leading=None):
        leading = leading or size * 1.35
        for line in textwrap.wrap(text, width_chars):
            self.text(x, y, font, size, line)
            y -= leading
        return y

    def rule(self, x0, y0, x1, y1, width=0.5):
        self.raw(b"%s w %s %s m %s %s l S\n" % (_n(width), _n(x0), _n(y0), _n(x1), _n(y1)))

    def rect(self, x, y, w, h, stroke=True, fill=None):
        if fill is not None:
            self.raw(b"%s rg %s %s %s %s re f 0 g\n" % (fill.encode(), _n(x), _n(y), _n(w), _n(h)))
        if stroke:
            self.raw(b"0.5 w %s %s %s %s re S\n" % (_n(x), _n(y), _n(w), _n(h)))

    def table(self, x, y, widths, rows, font="F1", size=11, header=True, row_h=22):
        total = sum(widths)
        for index, row in enumerate(rows):
            top = y - index * row_h
            if index == 0 and header:
                self.rect(x, top - row_h, total, row_h, stroke=False, fill="0.85 0.9 0.95")
            cx = x
            for cell, w in zip(row, widths):
                face = "F4" if index == 0 and header else font
                self.text(cx + 6, top - row_h + 7, face, size, cell)
                cx += w
            self.rule(x, top - row_h, x + total, top - row_h)
        self.rule(x, y, x + total, y)
        cx = x
        for w in [0] + list(widths):
            cx += w
            self.rule(cx, y, cx, y - row_h * len(rows))

    def footer(self):
        self.raw(b"q 1 0 0 1 0 18 cm /Fm1 Do Q\n")

    def inline(self, x, y, w, h, dictionary, data):
        self.raw(b"q %s 0 0 %s %s %s cm\nBI\n%s\nID\n" % (_n(w), _n(h), _n(x), _n(y), dictionary.encode()))
        self.raw(data)
        self.raw(b"\nEI Q\n")

    def bytes(self):
        return b"".join(self.parts)


def _n(value):
    if isinstance(value, float) and value == int(value):
        value = int(value)
    return str(value).encode() if not isinstance(value, bytes) else value


def _a85(data):
    return base64.a85encode(data) + b"~>"


def _runlength(data):
    """RunLengthDecode encoding (literal runs and repeats)."""
    out = bytearray()
    i = 0
    while i < len(data):
        run = 1
        while i + run < len(data) and run < 128 and data[i + run] == data[i]:
            run += 1
        if run > 1:
            out += bytes([257 - run, data[i]])
            i += run
            continue
        j = i
        while j < len(data) and j - i < 128 and (j + 1 >= len(data) or data[j + 1] != data[j]):
            j += 1
        out += bytes([j - i - 1]) + data[i:j]
        i = j
    out.append(128)
    return bytes(out)


def _bullet_rows():
    rows = []
    for y in range(16):
        row = 0
        for x in range(16):
            if (x - 7.5) ** 2 + (y - 7.5) ** 2 <= 7.2 ** 2:
                row |= 1 << (15 - x)
        rows.append(row.to_bytes(2, "big"))
    return b"".join(rows)


# --------------------------------------------------------------------------
# the writer with a hybrid cross-reference stream
# --------------------------------------------------------------------------
class HybridBuilder(PDFBuilder):
    """Object streams for chosen groups, free entries and PNG-Up predictor."""

    def build_hybrid(self, root, info, groups):
        out = bytearray(b"%PDF-" + self.version.encode() + b"\n%\xe2\xe3\xcf\xd3\n")
        offsets, compressed = {}, {}
        packed = set(n for group in groups for n in group)

        def emit(number, body):
            offsets[number] = len(out)
            out.extend(str(number).encode() + b" 0 obj\n" + body + b"\nendobj\n")

        for number in sorted(set(self._bodies) | set(self._streams)):
            if number in self._streams:
                entries, data = self._streams[number]
                emit(number, self._stream_bytes(entries, data))
            elif number not in packed:
                emit(number, self._bodies[number])
        next_number = self._next
        for group in groups:
            header, body = bytearray(), bytearray()
            for index, number in enumerate(group):
                header += str(number).encode() + b" " + str(len(body)).encode() + b" "
                body += self._bodies[number] + b"\n"
                compressed[number] = (next_number, index)
            entries = (b"/Type /ObjStm /N " + str(len(group)).encode() + b" /First " +
                       str(len(header)).encode() + b" /Filter /FlateDecode")
            emit(next_number, self._stream_bytes(entries, flate(bytes(header) + bytes(body))))
            next_number += 1
        xref_number = next_number
        size = xref_number + 1
        start = len(out)
        offsets[xref_number] = start
        free = [n for n in range(1, size) if n not in offsets and n not in compressed]
        successor = dict(zip([0] + free, free + [0]))
        rows = []
        for number in range(size):
            if number == 0 or number in free:
                gen = 65535 if number == 0 else 1
                rows.append(b"\x00" + successor[number].to_bytes(4, "big") + gen.to_bytes(2, "big"))
            elif number in compressed:
                holder, index = compressed[number]
                rows.append(b"\x02" + holder.to_bytes(4, "big") + index.to_bytes(2, "big"))
            else:
                rows.append(b"\x01" + offsets[number].to_bytes(4, "big") + (0).to_bytes(2, "big"))
        data, previous = bytearray(), bytes(7)
        for row in rows:                      # PNG "Up" predictor (type 2)
            data += b"\x02" + bytes((a - b) & 255 for a, b in zip(row, previous))
            previous = row
        ident = self._file_id(bytes(out))
        entries = (b"/Type /XRef /Size %d /W [1 4 2] /Root %d 0 R /Info %d 0 R /ID %s "
                   b"/DecodeParms << /Predictor 12 /Columns 7 >> /Filter /FlateDecode"
                   % (size, root, info, ident))
        emit(xref_number, self._stream_bytes(entries, flate(bytes(data))))
        out += b"startxref\n" + str(start).encode() + b"\n%%EOF\n"
        return bytes(out), free


# --------------------------------------------------------------------------
# the document
# --------------------------------------------------------------------------
def _page_one(c):
    c.text(72, 640, "F4", 30, NAME, kern=True)
    c.text(72, 598, "F2", 22, "Annual Report 2025")
    c.rule(72, 584, 540, 584, 1.5)
    c.paragraph(72, 556, "F2", 12.5,
                "Prepared for the Library Board and for the residents of Alderbrook. "
                "This is a fictional document: every name, number and address in it is invented, "
                "and it exists so that software can be tested on a pleasant, readable report.", 82)
    c.text(72, 480, "F4", 14, "In this report")
    for i, line in enumerate(["A letter from the Director", "The year in numbers",
                              "Programmes, events and collections", "Finances, thanks and contacts"]):
        c.text(90, 458 - i * 20, "F1", 12, "%d.  %s" % (i + 1, line))
    c.text(72, 340, "F1", 10, "Questions about this report: reports@example.org, 555-0100.")


def _page_two(c):
    c.text(72, 700, "F4", 20, "A letter from the Director")
    c.paragraph(72, 666, "F2", 12,
                "Dear neighbours, 2025 was the year the reading room finally got its new roof, "
                "and the year the children's corner outgrew its old shelves. More than 41,000 "
                "visits were recorded, and for the first time more books left the building on "
                "Saturdays than on any other day of the week.", 80)
    c.paragraph(72, 566, "F2", 12,
                "Our volunteers read aloud to 1,260 young listeners, repaired 3,400 well-loved "
                "books and taught 310 adults to use a tablet for the first time. None of it "
                "would have happened without the Friends of the Library and the gentle "
                "persistence of the Board.", 80)
    c.paragraph(72, 466, "F2", 12,
                "In 2026 we plan to open on Sunday afternoons, add a seed library beside the "
                "garden door, and begin the long job of cataloguing the town's photograph "
                "collection. Thank you for reading, borrowing and returning.", 80)
    c.text(72, 380, "F2", 12, "Jonas Quillfeather")
    c.text(72, 364, "F1", 10, "Director, Alderbrook Community Library")


def _page_three(c):
    c.text(72, 700, "F4", 20, "The year in numbers")
    c.table(72, 660, [190, 90, 90, 98], [
        ["Measure", "2024", "2025", "Change"],
        ["Visits", "37,900", "41,250", "+8.8%"],
        ["Items borrowed", "88,400", "93,150", "+5.4%"],
        ["New members", "612", "745", "+21.7%"],
        ["Story-time sessions", "96", "118", "+22.9%"],
        ["Computer bookings", "5,120", "4,870", "-4.9%"],
        ["Volunteer hours", "2,940", "3,310", "+12.6%"],
        ["Books repaired", "2,750", "3,400", "+23.6%"],
    ])
    c.paragraph(72, 450, "F2", 12,
                "Borrowing grew in every category except computer bookings, which fell as more "
                "members brought their own devices and used the free wireless network instead.", 82)


def _page_four(c):
    c.text(72, 500, "F4", 26, "Programmes")
    c.text(72, 470, "F2", 13, "What happened in the building, week by week.")


def _page_five(c):
    c.text(72, 700, "F4", 20, "Programmes for every age")
    bullet = _bullet_rows()
    data = _a85(_runlength(bullet))
    items = [
        "Story time for under-fives, every weekday at ten o'clock.",
        "Homework club with volunteer tutors, Monday to Thursday.",
        "Tablet and phone help for adults, first Saturday of the month.",
    ]
    for i, item in enumerate(items):
        y = 650 - i * 34
        c.inline(80, y - 2, 12, 12, "/D [1 0] /IM true /W 16 /H 16 /BPC 1 /F [/A85 /RL]", data)
        c.text(104, y, "F2", 13, item)
    # a CCITT Group 4 bookplate mask: full key and filter names, binary data
    c.inline(72, 470, 128, 96,
             "/ImageMask true /Decode [1 0] /Width %d /Height %d /BitsPerComponent 1 "
             "/Filter /CCITTFaxDecode /DecodeParms <</K -1 /Columns %d /Rows %d /BlackIs1 true>>"
             % (_LOGO_W, _LOGO_H, _LOGO_W, _LOGO_H), _b64(_LOGO_G4_B64))
    c.text(216, 520, "F1", 11, "The library bookplate, stored as a one-bit mask.")


def _page_six(c):
    c.text(72, 700, "F4", 20, "Events and exhibitions")
    c.table(72, 660, [150, 150, 168], [
        ["Event", "Date", "Place"],
        ["Spring book sale", "12 April", "Reading room"],
        ["Local history evening", "7 June", "Garden hall"],
        ["Summer reading launch", "21 June", "Children's corner"],
        ["Autumn poetry night", "18 October", "Reading room"],
    ])
    c.paragraph(72, 530, "F2", 12,
                "Details and booking links are on the events page. The note on the right of "
                "this page is a draft comment, stored as an annotation rather than as page text.", 82)
    c.text(72, 470, "F1", 11, "Events page: https://www.example.org/events")


def _page_seven(c):
    c.spaced(72, 700, "F4", 18, "COLLECTIONS AT A GLANCE")
    c.paragraph(72, 660, "F2", 12,
                "The lending collection holds 38,200 volumes. The reference room keeps 1,900 "
                "titles that never leave the building, and the local-history shelf, the "
                "pride of our archivist, holds 640 items about Alderbrook and its mills.", 82)
    c.text(72, 570, "F4", 13, "Most borrowed in 2025")
    for i, line in enumerate(["1. The Lamplighter's Almanac", "2. Seventeen Rivers",
                              "3. A Gardener's Year in Fog"]):
        c.text(90, 548 - i * 18, "F1", 12, line)


def _page_nine(c):
    c.text(72, 700, "F4", 20, "Icons and signage")
    c.paragraph(72, 668, "F2", 12,
                "The small pictures on this page are inline images; each is stored with a "
                "different colour space or filter.", 82)
    rgb = bytes(b for y in range(12) for x in range(12)
                for b in (255 if x > 5 else 40, 160 if y > 5 else 60, 90 + 12 * y))
    gray = bytearray(range(0, 256, 4))      # 64 bytes, one of them a " EI " sequence
    gray[27:31] = b" EI "
    palette = bytes.fromhex("1e3a8a f59e0b 10b981 f3f4f6")
    indexed = bytes((x // 2 + y // 2) % 4 for y in range(8) for x in range(8))
    cmyk = bytes(v for y in range(4) for x in range(4)
                 for v in (60 * x, 40 * y, 0 if (x + y) % 2 else 120, 10))
    rows = [
        ("RGB, Flate", "/W 12 /H 12 /BPC 8 /CS /RGB /F /Fl", flate(rgb)),
        ("Gray, no filter", "/W 8 /H 8 /BPC 8 /CS /G", bytes(gray)),
        ("Indexed, ASCIIHex", "/W 8 /H 8 /BPC 8 /CS [/Indexed /DeviceRGB 3 <%s>] /F /AHx" % palette.hex(),
         indexed.hex().encode() + b">"),
        ("CMYK, no filter", "/W 4 /H 4 /BPC 8 /CS /CMYK", cmyk),
    ]
    for i, (caption, dictionary, data) in enumerate(rows):
        y = 560 - i * 70
        c.inline(80, y, 48, 48, dictionary, data)
        c.text(150, y + 18, "F1", 12, caption)


def _page_ten(c):
    c.text(72, 700, "F4", 20, "Finances")
    c.table(72, 660, [230, 120, 118], [
        ["Item", "Amount", "Share"],
        ["Town grant", "48,200", "56%"],
        ["Friends of the Library", "12,750", "15%"],
        ["Fines and fees", "3,100", "4%"],
        ["Donations", "21,950", "25%"],
    ], size=11)
    c.text(72, 530, "F3", 12, "Total income:   €87,000")
    c.text(72, 512, "F3", 12, "Total spending: €84,350")
    c.text(72, 494, "F3", 12, "Carried over:   € 2,650")
    c.paragraph(72, 456, "F2", 12,
                "The surplus is reserved for the Sunday opening trial. Amounts are in euros "
                "and rounded to the nearest ten.", 82)


def _page_eleven(c):
    c.text(72, 700, "F4", 20, "Volunteers and thanks")
    c.paragraph(72, 668, "F2", 12,
                "Our thanks go to the 64 volunteers who gave their time this year, and in "
                "particular to the following people.", 82)
    for i, line in enumerate(["Anneliese Marchetti-Roy: story-time lead",
                              "Tobias Wren: repairs bench", "Priya Nandakumar-Hale: tablet help desk",
                              "Osvaldo Finch: local-history archive"]):
        c.text(90, 628 - i * 20, "F1", 12, "-  " + line)


def _page_twelve(c):
    c.text(72, 700, "F4", 20, "Contact and next steps")
    c.text(72, 660, "F1", 12, "Website: https://www.example.org/alderbrook-library")
    c.text(72, 640, "F1", 12, "E-mail: library@example.org")
    c.text(72, 620, "F1", 12, "Telephone: 555-0100")
    c.paragraph(72, 580, "F2", 12,
                "Opening hours are posted at the front desk and on the website. The Board meets "
                "on the first Tuesday of each month in the garden hall; everybody is welcome.", 82)


def build():
    pdf = HybridBuilder(version="1.6")

    # fonts ---------------------------------------------------------------
    def font(base):
        return pdf.add("<< /Type /Font /Subtype /Type1 /BaseFont /%s /Encoding /WinAnsiEncoding >>" % base)
    f1, f2, f4 = font("Helvetica"), font("Times-Roman"), font("Helvetica-Bold")
    cmap = (b"/CIDInit /ProcSet findresource begin\n12 dict begin\nbegincmap\n"
            b"/CIDSystemInfo << /Registry (Adobe) /Ordering (UCS) /Supplement 0 >> def\n"
            b"/CMapName /Adobe-Identity-UCS def\n/CMapType 2 def\n"
            b"1 begincodespacerange\n<00> <FF>\nendcodespacerange\n"
            b"1 beginbfrange\n<20> <7E> <0020>\nendbfrange\n"
            b"1 beginbfchar\n<80> <20AC>\nendbfchar\n"
            b"endcmap\nCMapName currentdict /CMap defineresource pop\nend\nend\n")
    to_unicode = pdf.add_stream("", cmap, flate_data=True)
    f3 = pdf.add("<< /Type /Font /Subtype /Type1 /BaseFont /Courier /Encoding /WinAnsiEncoding "
                 "/ToUnicode %d 0 R >>" % to_unicode)

    # forms: a letterhead (Fm1) that nests a rule (Fm2) ----------------------
    fm2 = pdf.add_stream("/Type /XObject /Subtype /Form /BBox [0 0 468 4]",
                         b"0.2 0.35 0.55 rg 0 0 468 1.5 re f\n", flate_data=True)
    fm1 = pdf.add_stream(
        "/Type /XObject /Subtype /Form /BBox [0 0 612 40] /Matrix [1 0 0 1 0 0] "
        "/Resources << /Font << /F1 %d 0 R >> /XObject << /Fm2 %d 0 R >> >>" % (f1, fm2),
        b"q 1 0 0 1 72 24 cm /Fm2 Do Q\nBT /F1 9 Tf 72 10 Td (" + _esc(FOOTER) + b") Tj ET\n",
        flate_data=True)

    resources = ("<< /ProcSet [/PDF /Text /ImageB /ImageC /ImageI] /Font << /F1 %d 0 R /F2 %d 0 R /F4 %d 0 R >> "
                 "/XObject << /Fm1 %d 0 R >> >>" % (f1, f2, f4, fm1))
    own_resources = pdf.add(
        "<< /ProcSet [/PDF /Text] /Font << /F1 %d 0 R /F2 %d 0 R /F3 %d 0 R /F4 %d 0 R >> "
        "/XObject << /Fm1 %d 0 R >> >>" % (f1, f2, f3, f4, fm1))

    # pages -----------------------------------------------------------------
    root_pages = pdf.reserve()
    node_a, node_b, node_b1, node_b2 = (pdf.reserve() for _ in range(4))
    builders = [_page_one, _page_two, _page_three, _page_four, _page_five, _page_six,
                _page_seven, None, _page_nine, _page_ten, _page_eleven, _page_twelve]
    parents = [node_a] * 5 + [node_b1] * 4 + [node_b] + [node_b2] * 2
    page_numbers = [pdf.reserve() for _ in builders]
    contents = {}
    annots = {}
    for index, make in enumerate(builders):
        c = Content()
        if make is None:                                  # page 8: a scanned fax
            c.inline(36, 36, 540, 700,
                     "/D [1 0] /IM true /W %d /H %d /BPC 1 /F [/A85 /CCF] /DP [null <</K -1 /Columns %d "
                     "/Rows %d /BlackIs1 true>>]"
                     % (_FAX_W, _FAX_H, _FAX_W, _FAX_H), _a85(_b64(_FAX_G4_B64)))
        else:
            make(c)
        c.footer()
        contents[index + 1] = pdf.add_stream("", c.bytes(), flate_data=True)

    # annotations -----------------------------------------------------------
    ap = pdf.add_stream("/Type /XObject /Subtype /Form /BBox [0 0 150 60] /Resources << /Font << /F1 %d 0 R >> >>" % f1,
                        b"1 1 0.8 rg 0 0 150 60 re f 0 g BT /F1 10 Tf 6 40 Td (Draft: confirm dates) Tj ET\n",
                        flate_data=True)
    note = pdf.add("<< /Type /Annot /Subtype /FreeText /Rect [400 440 550 500] /Contents (Draft: confirm dates) "
                   "/Subj (Text Box) /T (Editor) /F 4 /C [1 1 1] /DA (0 0 0 rg /F1 10 Tf) /AP << /N %d 0 R >> >>" % ap)
    link = pdf.add("<< /Type /Annot /Subtype /Link /Rect [72 466 330 482] /Border [0 0 0] "
                   "/A << /S /URI /URI (https://www.example.org/events) >> >>")
    web = pdf.add("<< /Type /Annot /Subtype /Link /Rect [72 656 380 672] /Border [0 0 0] "
                  "/A << /S /URI /URI (https://www.example.org/alderbrook-library) >> >>")
    mail = pdf.add("<< /Type /Annot /Subtype /Link /Rect [72 636 250 652] /Border [0 0 0] "
                   "/A << /S /URI /URI (mailto:library@example.org) >> >>")
    annots[6] = "[%d 0 R %d 0 R]" % (note, link)
    annots[12] = "[%d 0 R %d 0 R]" % (web, mail)

    for index, number in enumerate(page_numbers, start=1):
        extra = " /Annots " + annots[index] if index in annots else ""
        own = " /Resources %d 0 R" % own_resources if index == 10 else ""
        pdf.set(number, "<< /Type /Page /Parent %d 0 R /Contents %d 0 R%s%s >>"
                % (parents[index - 1], contents[index], own, extra))

    def kids(numbers):
        return "[" + " ".join("%d 0 R" % n for n in numbers) + "]"
    pn = page_numbers
    pdf.set(root_pages, "<< /Type /Pages /Kids %s /Count 12 /MediaBox [0 0 612 792] /CropBox [0 0 612 792] >>"
            % kids([node_a, node_b]))
    pdf.set(node_a, "<< /Type /Pages /Parent %d 0 R /Kids %s /Count 5 /Resources %s >>"
            % (root_pages, kids(pn[0:5]), resources))
    pdf.set(node_b, "<< /Type /Pages /Parent %d 0 R /Kids %s /Count 7 /Resources %s >>"
            % (root_pages, kids([node_b1, pn[9], node_b2]), resources))
    pdf.set(node_b1, "<< /Type /Pages /Parent %d 0 R /Kids %s /Count 4 >>" % (node_b, kids(pn[5:9])))
    pdf.set(node_b2, "<< /Type /Pages /Parent %d 0 R /Kids %s /Count 2 >>" % (node_b, kids(pn[10:12])))

    # outlines, metadata, info, catalog --------------------------------------
    titles = [("Cover", 1), ("Letter from the Director", 2), ("The year in numbers", 3),
              ("Programmes", 5), ("Events", 6), ("Finances", 10), ("Contact", 12)]
    outline_root = pdf.reserve()
    items = [pdf.reserve() for _ in titles]
    for i, (title, page) in enumerate(titles):
        links = ""
        if i > 0:
            links += " /Prev %d 0 R" % items[i - 1]
        if i < len(items) - 1:
            links += " /Next %d 0 R" % items[i + 1]
        pdf.set(items[i], "<< /Title (%s) /Parent %d 0 R /Dest [%d 0 R /Fit]%s >>"
                % (title, outline_root, pn[page - 1], links))
    pdf.set(outline_root, "<< /Type /Outlines /First %d 0 R /Last %d 0 R /Count %d >>"
            % (items[0], items[-1], len(items)))
    xmp = (b'<?xpacket begin="\xef\xbb\xbf" id="W5M0MpCehiHzreSzNTczkc9d"?>\n'
           b'<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">'
           b'<rdf:Description xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title>Alderbrook Community '
           b'Library Annual Report 2025</dc:title><dc:creator>Alderbrook Community Library (fictional)'
           b'</dc:creator></rdf:Description></rdf:RDF></x:xmpmeta>\n<?xpacket end="w"?>')
    metadata = pdf.add_stream("/Type /Metadata /Subtype /XML", xmp)
    pdf.add("<< /Type /Catalog >>")            # placeholder replaced below
    catalog = pdf._next - 1
    pdf.set(catalog, "<< /Type /Catalog /Pages %d 0 R /Outlines %d 0 R /Metadata %d 0 R >>"
            % (root_pages, outline_root, metadata))
    info = pdf.add("<< /Title (Alderbrook Community Library Annual Report 2025) /Author (Alderbrook Community Library) "
                   "/Creator (Library publications desk) /Producer (pdfreader example generator) "
                   "/CreationDate (D:20260105090000+00'00') /ModDate (D:20260105090000+00'00') >>")

    # two object numbers that an earlier revision used and later freed
    pdf.reserve()
    pdf.reserve()

    structure = [catalog, info, outline_root, root_pages, node_a, node_b, node_b1, node_b2] + \
        [n for n in page_numbers if n != page_numbers[9]]
    fonts_and_resources = [f1, f2, f3, f4, own_resources]
    small = items + [note, link, web, mail]
    data, free = pdf.build_hybrid(catalog, info, [structure, fonts_and_resources, small])
    return data
