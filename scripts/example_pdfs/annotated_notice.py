"""Generator for ``doc/examples/pdfs/annotated-garden-notice.pdf``.

Story: a one-page, fictional notice from the "Marrowfield Allotment Society"
inviting neighbours to a spring planting day, with three clickable links.

The file imitates the layout of a PDF exported by a desktop word processor
through an operating-system PDF context, because that layout once exercised
parser corner cases. Covered here:

* PDF 1.3 with a classic cross-reference table, the content stream as the
  very first object, and ``/Length`` stored as an indirect object after it.
* Objects written in a scrambled physical order (annotations in reverse, the
  Info dictionary last) while the cross-reference table is in numeric order.
* A ``/Info`` date written as ``D:YYYYMMDDHHmmSSZ00'00'`` (a ``Z`` followed
  by an offset), which the date parser must still understand.
* Content stream wrapped at about 80 columns, text shown by ``TJ`` arrays of
  one or two glyphs with tiny kerning adjustments and large negative
  adjustments standing for word gaps, font size 1 scaled by the text matrix,
  an empty ``BT ET`` pair, and nested ``BDC``/``EMC`` marked content.
* A simple TrueType font (not embedded) with ``MacRomanEncoding`` and a sparse
  ``/Widths`` array; the "fi" ligature is written as the MacRoman byte 0xDE.
* A page ``/Annots`` array held in an indirect object, with three ``Link``
  annotations: ``/Border [0 0 0]``, fractional ``/Rect`` numbers, an indirect
  action dictionary and an indirect URI string each; two ``http`` URIs and one
  ``mailto:`` URI; annotation objects not in array order.
* A tagged structure tree (``/MarkInfo``, ``/StructTreeRoot``) and an
  orphan destination object that nothing references.

Historical issues protected (issue numbers are from the project tracker):

* Issue 43 - extract hyperlinks (URIs live in annotations, not in page text).
* Issue 76 - page annotations belong on ``SimpleCanvas``.
* The parser must cope with indirect stream lengths, out-of-order objects and
  split-up ``TJ`` text (``strings`` for the title is one glyph per fragment).
* Commit bd5aae6 added "current page hyperlinks & annotations" using the
  original sample that this file replaces.

Consumers: ``doc/tutorial.rst``, ``doc/examples/task-recipes.rst``,
``doc/cli.rst``, ``doc/metadata.rst``, ``doc/pdf-compatibility.rst``,
``doc/malformed-pdfs.rst``, ``doc/streaming.rst``, ``pdfreader/test_cli.py``,
``pdfreader/viewer/test_annotations.py``, ``pdfreader/viewer/test_streaming.py``
and ``pdfreader/viewer/test_annotated_notice.py``.
"""
from scripts.example_pdfs.writer import flate

OUTPUT = "doc/examples/pdfs/annotated-garden-notice.pdf"

# Standard Helvetica advance widths for codes 32..126 (1/1000 em).
_WIDTHS = dict(zip(range(32, 127), [
    278, 278, 355, 556, 556, 889, 667, 191, 333, 333, 389, 584, 278, 333, 278, 278,
    556, 556, 556, 556, 556, 556, 556, 556, 556, 556, 278, 278, 584, 584, 584, 556,
    1015, 667, 667, 722, 722, 667, 611, 778, 722, 278, 500, 667, 556, 833, 722, 778,
    667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611, 278, 278, 278, 469, 556,
    333, 556, 556, 500, 556, 556, 278, 556, 556, 222, 222, 500, 222, 833, 556, 556,
    556, 556, 333, 500, 278, 556, 500, 722, 500, 500, 500, 334, 260, 334, 584]))
_WIDTHS[0xDE] = 500  # MacRoman "fi" ligature

FIRST_CHAR, LAST_CHAR = 32, 222
LEFT, WIDTH = 72, 468
BLUE = "0.05 0.35 0.85"

URIS = [
    "http://www.example.org/marrowfield",
    "http://example.com",
    "mailto:plots@example.org",
]


def _code(ch):
    return 0xDE if ch == "ﬁ" else ord(ch)


def _glyphs(text):
    """Split text into glyph groups (one or two chars), 'fi' as one glyph."""
    text = text.replace("fi", "ﬁ")
    out, i = [], 0
    while i < len(text):
        if text[i] == " ":
            out.append(" ")
            i += 1
            continue
        step = 2 if (i + 1 < len(text) and text[i + 1] != " " and i % 3 == 0) else 1
        out.append(text[i:i + step])
        i += step
    return out


def _escape(s):
    out = []
    for ch in s:
        if ch in "()\\":
            out.append("\\" + ch)
        elif ch == "ﬁ":
            out.append("\\336")
        else:
            out.append(ch)
    return "".join(out)


def _kern(glyph):
    return 0.2 if glyph[-1] in "tf,.I" else -0.2


def _tj(text, gap):
    """Return (tokens, advance in text-space units of 1/1000 em)."""
    tokens, advance = [], 0.0
    for glyph in _glyphs(text):
        adj = gap if glyph == " " else _kern(glyph)
        tokens.append("(%s)" % _escape(glyph))
        tokens.append(("%.1f" % adj).rstrip("0").rstrip(".") if adj else "0")
        advance += sum(_WIDTHS[_code(c)] for c in glyph) - adj
    return tokens, advance


def _num(value):
    text = ("%.4f" % value).rstrip("0").rstrip(".")
    return text if text else "0"


def _wrap(text, width=78):
    """Wrap at spaces that are outside parentheses (tokens joined by " ")."""
    lines, current = [], ""
    for token in text:
        if current and len(current) + 1 + len(token) > width:
            lines.append(current)
            current = token
        else:
            current = (current + " " + token) if current else token
    lines.append(current)
    return "\n".join(lines)


class _Page(object):
    def __init__(self):
        self.ops = []
        self.rects = {}
        self.underlines = []

    def piece(self, mcid, size, x, y, color, text, gap, link=None):
        tokens, adv = _tj(text, gap)
        width = adv * size / 1000.0
        head = ["/P", "<<", "/MCID", str(mcid), ">>", "BDC"]
        body = ["q", "1", "0", "0", "1", str(LEFT), _num(y), "cm", "BT",
                str(size), "0", "0", str(size), _num(x - LEFT), "0", "Tm",
                "/TT1", "1", "Tf", "["] + tokens + ["]", "TJ", "ET", "Q"]
        if color:
            body = [color + " sc"] + body
        else:
            body = ["0 0 0 sc"] + body
        self.ops.extend(head + body + ["EMC"])
        if link is not None:
            self.rects[link] = [x, y - 0.22 * size - 0.5, x + width, y + size * 0.77]
            self.underlines.append((x, x + width, y - 2.5))
        return width


def _justify_gap(text, size, extra_pieces=""):
    """Gap (TJ units) that stretches a line of text to the column width."""
    _, adv = _tj(text, 0)
    spaces = text.count(" ")
    natural = adv * size / 1000.0
    return -round((WIDTH - natural) / spaces / size * 1000.0, 1)


def _content():
    page = _Page()
    ops = page.ops
    ops += ["q", "Q", "q", "0", "0", "612", "792", "re", "W", "n", "/Cs1", "cs",
            "1", "1", "1", "sc", "0", "792", "m", "612", "792", "l", "612", "0",
            "l", "0", "0", "l", "h", "f", "Q", "q", "66", "72", "480", "654", "re", "W", "n", "/Cs1", "cs"]
    # title: 24 pt, no gaps to justify
    page.piece(1, 24, LEFT, 696.5195, "0 0 0", "Ready for Spring Planting?", 0.2)

    # paragraph 1 (5 lines, 14 pt, 17 pt leading)
    link1 = "Marrowfield Society"
    lines = [
        (link1, " invites every neighbour to the spring"),
        (None, "planting day on Saturday the fourth of May. Seed packets, compost"),
        (None, "and borrowed tools are free for members of the allotment, and the"),
        (None, "tea tent opens at ten. Plots by the east fence are still unclaimed,"),
        (None, "so please fill in the sign-up sheet at the gate office before the"),
        (None, "end of April."),
    ]
    ops += ["/P", "<<", "/MCID", "2", ">>", "BDC"]
    y = 648.2197
    mcid = 3
    for index, (link, rest) in enumerate(lines):
        full = (link or "") + rest
        last = index == len(lines) - 1
        gap = -80.3 if last else _justify_gap(full, 14)
        if link:
            w = page.piece(mcid, 14, LEFT, y, BLUE, link, gap, link=0)
            mcid += 1
            page.piece(mcid, 14, LEFT + w, y, None, rest + " ", gap)
        else:
            page.piece(mcid, 14, LEFT, y, None, rest + (" " if not last else ""), gap)
        mcid += 1
        y -= 17
    ops += ["EMC"]

    # paragraph 2: the guide link on a line of its own plus an empty text object
    ops += ["/P", "<<", "/MCID", str(mcid), ">>", "BDC"]
    mcid += 1
    y = 512.2197
    page.piece(mcid, 14, LEFT, y, BLUE, "Planting guide", 0.2, link=1)
    mcid += 1
    ops += ["/P", "<<", "/MCID", str(mcid), ">>", "BDC", "q", "1", "0", "0", "1",
            str(LEFT), _num(y), "cm", "BT", "ET", "Q", "EMC", "EMC"]
    mcid += 1

    # paragraph 3: contact line, plain text then a mailto link
    ops += ["/P", "<<", "/MCID", str(mcid), ">>", "BDC"]
    mcid += 1
    y = 461.2197
    lead = "Questions about your plot? Write to "
    w = page.piece(mcid, 14, LEFT, y, None, lead, 0.2)
    mcid += 1
    page.piece(mcid, 14, LEFT + w, y, BLUE, "plots@example.org", 0.2, link=2)
    ops += ["EMC"]

    # underlines for the three links, drawn after the text
    ops += ["0.6904297", "w", "/Cs1", "CS", BLUE, "SC"]
    for x0, x1, yy in page.underlines:
        ops += ["q", "1", "0", "0", "1", "0", "0", "cm", _num(x0), _num(yy), "m",
                _num(x1), _num(yy), "l", "S", "Q"]
    ops += ["Q"]
    return _wrap(ops), page.rects


def build():
    content, rects = _content()
    data = flate(content.encode("latin-1"))
    objs = {}
    objs[4] = (b"<< /Length 5 0 R /Filter /FlateDecode >>", data)
    objs[5] = b"%d" % len(data)
    objs[2] = (b"<< /Type /Page /Parent 3 0 R /Resources 6 0 R /Contents 4 0 R "
               b"/MediaBox [0 0 612 792]\n/Annots 9 0 R >>")
    objs[6] = b"<< /ProcSet [ /PDF /Text ] /ColorSpace << /Cs1 7 0 R >> /Font << /TT1 8 0 R\n>> >>"
    objs[7] = (b"[ /CalRGB << /WhitePoint [ 0.9505 1 1.089 ] /Gamma [ 2.2 2.2 2.2 ] "
               b"/Matrix [ 0.4124 0.2126 0.0193 0.3576 0.7152 0.1192 0.1805 0.0722 0.9505 ] >> ]")
    objs[9] = b"[ 10 0 R 11 0 R 12 0 R ]"
    # annotation objects: 10 -> link 0, 11 -> link 1, 12 -> link 2
    for k in range(3):
        rect = " ".join(_num(v) for v in rects[k])
        objs[10 + k] = ("<< /A %d 0 R /Border [ 0 0 0 ] /Type /Annot /Subtype /Link "
                        "/Rect [%s]\n>>" % (35 + 2 * k, rect)).encode()
        objs[35 + 2 * k] = ("<< /Type /Action /S /URI /URI %d 0 R >>" % (36 + 2 * k)).encode()
        objs[36 + 2 * k] = ("(%s)" % URIS[k]).encode()
    objs[13] = b"[ 2 0 R /XYZ 0 792 0 ]"
    # structure tree
    objs[17] = b"<< /Type /StructTreeRoot /K 16 0 R >>"
    objs[16] = b"<< /Type /StructElem /S /Document /P 17 0 R /K [ 18 0 R 19 0 R 20 0 R 21 0 R\n]  >>"
    objs[18] = b"<< /Type /StructElem /S /P /P 16 0 R /Pg 2 0 R /K 1  >>"
    objs[19] = (b"<< /Type /StructElem /S /P /P 16 0 R /K [ 22 0 R 23 0 R 24 0 R 25 0 R 26 0 R\n"
                b"27 0 R 28 0 R ]  >>")
    objs[22] = b"<< /Type /StructElem /S /Link /P 19 0 R /Pg 2 0 R /K 3  >>"
    for n, m in zip(range(23, 29), range(4, 10)):
        objs[n] = ("<< /Type /StructElem /S /Span /P 19 0 R /Pg 2 0 R /K %d  >>" % m).encode()
    objs[20] = b"<< /Type /StructElem /S /P /P 16 0 R /K [ 30 0 R 31 0 R ]  >>"
    objs[30] = b"<< /Type /StructElem /S /Link /P 20 0 R /Pg 2 0 R /K 11  >>"
    objs[31] = b"<< /Type /StructElem /S /Span /P 20 0 R /Pg 2 0 R /K 12  >>"
    objs[21] = b"<< /Type /StructElem /S /P /P 16 0 R /K [ 32 0 R 33 0 R ]  >>"
    objs[32] = b"<< /Type /StructElem /S /Span /P 21 0 R /Pg 2 0 R /K 14  >>"
    objs[33] = b"<< /Type /StructElem /S /Link /P 21 0 R /Pg 2 0 R /K 15  >>"
    objs[3] = b"<< /Type /Pages /MediaBox [0 0 612 792] /Count 1 /Kids [ 2 0 R ] >>"
    objs[34] = b"<< /Type /Catalog /Pages 3 0 R /MarkInfo << /Marked true >> /StructTreeRoot\n17 0 R >>"
    widths = " ".join(str(_WIDTHS.get(c, 0)) for c in range(FIRST_CHAR, LAST_CHAR + 1))
    objs[8] = ("<< /Type /Font /Subtype /TrueType /BaseFont /KQXZVB+Helvetica /FontDescriptor\n"
               "41 0 R /Encoding /MacRomanEncoding /FirstChar %d /LastChar %d /Widths [ %s ] >>"
               % (FIRST_CHAR, LAST_CHAR, widths)).encode()
    objs[41] = (b"<< /Type /FontDescriptor /FontName /KQXZVB+Helvetica /Flags 32 "
                b"/FontBBox [-951 -481 1445 1122]\n/ItalicAngle 0 /Ascent 770 /Descent -230 "
                b"/CapHeight 717 /StemV 98 /XHeight\n523 /StemH 85 /AvgWidth 441 /MaxWidth 1500 >>")
    objs[1] = (b"<< /Title (Marrowfield spring planting notice) /Producer "
               b"(Fictional OS Version 12.1 \\(Build 12A100\\) PDFContext)\n"
               b"/Creator (Gardenpress) /CreationDate (D:20230314091500Z00'00') "
               b"/ModDate (D:20230314091500Z00'00')\n>>")

    physical = [4, 5, 2, 6, 9, 7, 17, 16, 18, 19, 22, 23, 24, 25, 26, 27, 28, 20, 30, 31,
                21, 32, 33, 3, 34, 13, 12, 35 + 4, 36 + 4, 11, 35 + 2, 36 + 2, 10, 35, 36,
                8, 41, 1]
    assert sorted(physical) == sorted(objs), set(objs) ^ set(physical)
    out = bytearray(b"%PDF-1.3\n%\xc4\xe5\xf2\xe5\xeb\xa7\xf3\xa0\xd0\xc4\xc6\n")
    offsets = {}
    for n in physical:
        offsets[n] = len(out)
        body = objs[n]
        out += b"%d 0 obj\n" % n
        if isinstance(body, tuple):
            out += body[0] + b"\nstream\n" + body[1] + b"\nendstream"
        else:
            out += body
        out += b"\nendobj\n"
    size = max(offsets) + 1
    start = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % size
    for n in range(1, size):
        if n in offsets:
            out += b"%010d 00000 n \n" % offsets[n]
        else:
            out += b"0000000000 00000 f \n"
    ident = __import__("hashlib").md5(bytes(out)).hexdigest().encode()
    out += (b"trailer\n<< /Size %d /Root 34 0 R /Info 1 0 R /ID [ <" % size + ident +
            b">\n<" + ident + b"> ] >>\nstartxref\n%d\n%%%%EOF\n" % start)
    return bytes(out)
