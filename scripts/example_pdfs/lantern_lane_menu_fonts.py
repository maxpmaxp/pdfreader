"""Lantern Lane Tea Room: a fictional three-page menu used to document fonts.

Story: an invented tea room prints a title in a block-capital display face,
a text menu in Times/Helvetica/Arial-style fonts, and a small lantern
ornament between sections.  Every name, address, number and e-mail is made up
(555-01xx numbers, example.org).

Corner cases covered
--------------------
* Embedded Type 1 subset fonts reached through ``FontDescriptor.FontFile``
  (Flate-compressed through a one-element ``/Filter`` array, ``Length1/2/3``, subset tag ``AAAAAA+``) with
  ``WinAnsiEncoding`` (``LanternBlock``: the display face, written here from
  scratch as a tiny original Type 1 program with eexec-encrypted glyphs).
* An embedded symbolic Type 1 font (``FontDescriptor.Flags`` 4) with no
  ``/Encoding`` and no ``/ToUnicode``: code ``0x67`` ("g") is the lantern
  ornament, which has no Unicode mapping, so it is the one unresolved glyph
  (pages 1, 2, 3 -> count 3 in the diagnostics report).
* Non-embedded Type 1 standard fonts (Times-Roman, Helvetica-Bold) and
  non-embedded TrueType fonts (``ArialMT``) with ``WinAnsiEncoding``, one TrueType
  font with and one without a ``FontDescriptor``; none has ``/ToUnicode``.
* The same font objects reached through different resource names per page
  (``T1_0``..``TT1`` on page 1, ``F12``..``F34`` on pages 2 and 3), and a
  font used only on the last page (``F34``).
* Document metadata: a ``CreationDate`` without an apostrophe offset
  (``D:...Z``, kept as a string) next to a complete ``ModDate`` (parsed to a
  ``datetime``), and a catalog ``/Metadata`` XMP stream whose packet begins
  ``<?xpacket begin="...`` (Flate-encoded).

Historical record this protects
-------------------------------
* commit d4c52a1 "font and cmap examples added": the original sample for the
  font-extraction and CMap guides (FontFile stream, ``Filter`` of
  ``FlateDecode``, resource names ``T1_0``..``TT1``).
* #160 / #179 / #181 (opt-in unknown-glyph policies: legacy, diagnose,
  replace, escape, raise, ``glyph_resolver``): a font code that cannot be
  mapped to Unicode, reported by font key, code, count and pages.
* Metadata guide: date parsing (string vs ``datetime``) and the raw catalog
  XMP stream.

Consumers
---------
doc/examples/extract_fonts.rst (doctests), doc/text-extraction.rst
(unknown-glyph policy doctests), doc/metadata.rst (dates and XMP stream
doctests), doc/cli.rst (``--diagnostics`` console example, not executed).
"""
from scripts.example_pdfs.writer import PDFBuilder, flate

OUTPUT = "doc/examples/pdfs/lantern-lane-menu-fonts.pdf"


# -- a tiny original Type 1 font program writer ------------------------------

def _number(value):
    if -107 <= value <= 107:
        return bytes([value + 139])
    if 108 <= value <= 1131:
        value -= 108
        return bytes([247 + value // 256, value % 256])
    if -1131 <= value <= -108:
        value = -value - 108
        return bytes([251 + value // 256, value % 256])
    return b"\xff" + (value & 0xFFFFFFFF).to_bytes(4, "big")


def _encrypt(data, key, lead):
    out = bytearray()
    for byte in lead + data:
        cipher = byte ^ (key >> 8)
        key = ((cipher + key) * 52845 + 22719) & 0xFFFF
        out.append(cipher)
    return bytes(out)


class _Glyph(object):
    """Charstring builder: filled rectangles and polygons only."""

    def __init__(self, width):
        self.width = width
        self.ops = [_number(0) + _number(width) + bytes([13])]  # sbx wx hsbw
        self.cur = (0, 0)

    def _move(self, x, y):
        self.ops.append(_number(x - self.cur[0]) + _number(y - self.cur[1]) + bytes([21]))
        self.cur = (x, y)

    def polygon(self, points):
        self._move(*points[0])
        for x, y in points[1:]:
            self.ops.append(_number(x - self.cur[0]) + _number(y - self.cur[1]) + bytes([5]))
            self.cur = (x, y)
        self.ops.append(bytes([9]))

    def rect(self, x, y, w, h):
        self.polygon([(x, y), (x + w, y), (x + w, y + h), (x, y + h)])

    def data(self):
        return b"".join(self.ops) + bytes([14])


def _type1(name, glyphs, encoding_lines, bbox):
    """Return (program bytes, length1, length2, length3)."""
    clear = (
        "%!PS-AdobeFont-1.0: {0} 1.0\n"
        "11 dict begin\n"
        "/FontInfo 2 dict dup begin /Notice (Original example font) readonly def "
        "/FullName ({0}) readonly def end readonly def\n"
        "/FontName /{0} def\n/PaintType 0 def\n/FontType 1 def\n"
        "/FontMatrix [0.001 0 0 0.001 0 0] readonly def\n"
        "{1}\n/FontBBox {{{2}}} readonly def\n"
        "currentdict end\ncurrentfile eexec\n"
    ).format(name, encoding_lines, " ".join(str(v) for v in bbox)).encode("latin-1")
    private = bytearray()
    private += (b"dup /Private 6 dict dup begin\n"
                b"/RD {string currentfile exch readstring pop} executeonly def\n"
                b"/ND {noaccess def} executeonly def\n"
                b"/NP {noaccess put} executeonly def\n"
                b"/BlueValues [] def\n/password 5839 def\n/lenIV 4 def\n")
    private += b"/CharStrings %d dict dup begin\n" % (len(glyphs) + 1)
    notdef = _Glyph(500)
    for gname, glyph in [(".notdef", notdef)] + list(glyphs):
        enc = _encrypt(glyph.data(), 4330, b"\x00\x00\x00\x00")
        private += b"/" + gname.encode() + b" %d RD " % len(enc) + enc + b" ND\n"
    private += b"end\nend\nreadonly put\nnoaccess put\ndup /FontName get exch definefont pop\nmark currentfile closefile\n"
    encrypted = _encrypt(bytes(private), 55665, b"\x4c\x61\x6e\x74")
    trailer = (b"0" * 64 + b"\n") * 8 + b"cleartomark\n"
    return clear + encrypted + trailer, len(clear), len(encrypted), len(trailer)


def _block_font():
    def g(width, rects):
        glyph = _Glyph(width)
        for rect in rects:
            glyph.rect(*rect)
        return glyph

    stem = 140
    letters = [
        ("T", g(760, [(0, 560, 700, stem), (280, 0, stem, 560)])),
        ("E", g(760, [(0, 0, stem, 700), (140, 560, 500, stem), (140, 280, 420, stem), (140, 0, 500, stem)])),
        ("A", g(760, [(0, 0, stem, 700), (560, 0, stem, 700), (140, 560, 420, stem), (140, 280, 420, stem)])),
        ("R", g(760, [(0, 0, stem, 700), (140, 560, 420, stem), (560, 280, stem, 420), (140, 280, 420, stem), (560, 0, stem, 280)])),
        ("O", g(760, [(0, 0, stem, 700), (560, 0, stem, 700), (140, 560, 420, stem), (140, 0, 420, stem)])),
        ("M", g(760, [(0, 0, stem, 700), (560, 0, stem, 700), (140, 560, 420, stem), (280, 280, stem, 280)])),
        ("N", g(760, [(0, 0, stem, 700), (560, 0, stem, 700), (140, 420, stem, stem), (280, 280, stem, stem), (420, 140, stem, stem)])),
        ("U", g(760, [(0, 140, stem, 560), (560, 140, stem, 560), (0, 0, 700, stem)])),
        ("space", g(380, [])),
    ]
    return _type1("AAAAAA+LanternBlock", letters, "/Encoding StandardEncoding def", (0, 0, 700, 700))


def _ornament_font():
    lantern = _Glyph(800)
    lantern.rect(340, 700, 120, 80)                       # hook
    lantern.rect(200, 620, 400, 60)                       # cap
    lantern.polygon([(200, 580), (600, 580), (700, 300), (600, 20), (200, 20), (100, 300)])  # body
    lantern.rect(240, 0, 320, 40)                         # base
    encoding = ("/Encoding 256 array 0 1 255 {1 index exch /.notdef put} for "
                "dup 103 /lantern put readonly def")
    return _type1("BBBBBB+LanternOrnaments", [("lantern", lantern)], encoding, (0, 0, 800, 780))


# -- page content -------------------------------------------------------------

def _text(font, size, x, y, *strings):
    out = "BT /%s %s Tf %s %s Td\n" % (font, size, x, y)
    for s in strings:
        out += "(%s) Tj\n" % s
    return out + "ET\n"


def build():
    pdf = PDFBuilder(version="1.6")

    def font_file(program):
        data, l1, l2, l3 = program
        # /Filter given as an array (the one-element form some producers use).
        return pdf.add_stream("/Length1 %d /Length2 %d /Length3 %d /Filter [/FlateDecode]"
                              % (l1, l2, l3), flate(data))

    block_prog = _block_font()
    block_file = font_file(block_prog)
    block_desc = pdf.add(
        "<< /Type /FontDescriptor /FontName /AAAAAA+LanternBlock /Flags 32 "
        "/FontBBox [0 0 700 700] /ItalicAngle 0 /Ascent 700 /Descent 0 /CapHeight 700 "
        "/StemV 140 /FontFile %d 0 R >>" % block_file)
    widths = " ".join("380" if c == 32 else "760" if chr(c).isupper() else "0"
                      for c in range(32, 91))
    block = pdf.add(
        "<< /Type /Font /Subtype /Type1 /BaseFont /AAAAAA+LanternBlock "
        "/Encoding /WinAnsiEncoding /FirstChar 32 /LastChar 90 /Widths [%s] "
        "/FontDescriptor %d 0 R >>" % (widths, block_desc))
    orn_file = font_file(_ornament_font())
    orn_desc = pdf.add(
        "<< /Type /FontDescriptor /FontName /BBBBBB+LanternOrnaments /Flags 4 "
        "/FontBBox [0 0 800 780] /ItalicAngle 0 /Ascent 780 /Descent 0 /CapHeight 700 "
        "/StemV 0 /CharSet (/lantern) /FontFile %d 0 R >>" % orn_file)
    ornament = pdf.add(
        "<< /Type /Font /Subtype /Type1 /BaseFont /BBBBBB+LanternOrnaments "
        "/FirstChar 103 /LastChar 103 /Widths [800] /FontDescriptor %d 0 R >>" % orn_desc)
    times = pdf.add("<< /Type /Font /Subtype /Type1 /BaseFont /Times-Roman /Encoding /WinAnsiEncoding >>")
    helv_bold = pdf.add("<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>")
    arial_desc = pdf.add(
        "<< /Type /FontDescriptor /FontName /ArialMT /Flags 32 /FontBBox [-665 -325 2000 1006] "
        "/ItalicAngle 0 /Ascent 905 /Descent -212 /CapHeight 716 /StemV 80 >>")
    arial_a = pdf.add("<< /Type /Font /Subtype /TrueType /BaseFont /ArialMT /Encoding /WinAnsiEncoding "
                      "/FontDescriptor %d 0 R >>" % arial_desc)
    arial_b = pdf.add("<< /Type /Font /Subtype /TrueType /BaseFont /ArialMT /Encoding /WinAnsiEncoding >>")
    times_bold = pdf.add("<< /Type /Font /Subtype /Type1 /BaseFont /Times-Bold /Encoding /WinAnsiEncoding >>")

    pages_ref = pdf.reserve()
    page1 = (
        _text("T1_0", 40, 72, 700, "TEA ROOM") +
        _text("T1_1", 14, 72, 660, "Lantern Lane Tea Room, 12 Quill Street, Brindlemoor") +
        _text("T1_1", 12, 72, 630, "Telephone (555) 010-0142") +
        _text("T1_2", 24, 250, 626, "g") +
        _text("T1_1", 12, 280, 630, "Fax (555) 010-0143") +
        _text("TT0", 11, 72, 600, "Write to hello@example.org. Open Tuesday to Sunday, 9:00 to 17:00.") +
        _text("TT1", 11, 72, 580, "Reservations for parties of six or more are recommended.") +
        _text("T1_1", 12, 72, 540, "A short menu of teas and cakes follows; the font notes are on page 3.")
    )
    page2 = (
        _text("F17", 18, 72, 700, "Teas") +
        _text("F12", 12, 72, 676, "Green sencha, smoked lapsang and a pot of spiced chai.") +
        _text("F22", 18, 72, 650, "g") +
        _text("F12", 12, 100, 652, "Served with honey from the rooftop hives.") +
        _text("F17", 18, 72, 610, "Cakes") +
        _text("F12", 12, 72, 586, "Lemon drizzle, seed loaf and brown sugar scones.")
    )
    page3 = (
        _text("F17", 18, 72, 700, "Font notes") +
        _text("F34", 14, 72, 672, "Bold serif for prices") +
        _text("F12", 12, 72, 650, "The title face is an embedded subset; the body is not embedded.") +
        _text("F22", 18, 72, 620, "g") +
        _text("F12", 12, 100, 622, "The lantern marks a code with no Unicode mapping.")
    )

    def make_page(content, fonts):
        stream = pdf.add_stream("", content, flate_data=True)
        entries = " ".join("/%s %d 0 R" % kv for kv in fonts)
        return pdf.add("<< /Type /Page /Parent %d 0 R /MediaBox [0 0 612 792] "
                       "/Resources << /Font << %s >> /ProcSet [/PDF /Text] >> /Contents %d 0 R >>"
                       % (pages_ref, entries, stream))

    p1 = make_page(page1, [("T1_0", block), ("T1_1", times), ("T1_2", ornament),
                           ("TT0", arial_a), ("TT1", arial_b)])
    p2 = make_page(page2, [("F12", times), ("F17", helv_bold), ("F22", ornament)])
    p3 = make_page(page3, [("F12", times), ("F17", helv_bold), ("F22", ornament), ("F34", times_bold)])
    pdf.set(pages_ref, "<< /Type /Pages /Kids [%d 0 R %d 0 R %d 0 R] /Count 3 >>" % (p1, p2, p3))

    xmp = (
        b'<?xpacket begin="\xef\xbb\xbf" id="W5M0MpCehiHzreSzNTczkc9d"?>\n'
        b'<x:xmpmeta xmlns:x="adobe:ns:meta/">\n'
        b'  <rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">\n'
        b'    <rdf:Description rdf:about="" xmlns:dc="http://purl.org/dc/elements/1.1/" '
        b'xmlns:xmp="http://ns.adobe.com/xap/1.0/">\n'
        b'      <dc:title><rdf:Alt><rdf:li xml:lang="x-default">Lantern Lane Tea Room menu</rdf:li></rdf:Alt></dc:title>\n'
        b'      <xmp:CreatorTool>Lantern Lane Print Desk</xmp:CreatorTool>\n'
        b'    </rdf:Description>\n  </rdf:RDF>\n</x:xmpmeta>\n<?xpacket end="w"?>')
    metadata = pdf.add_stream("/Type /Metadata /Subtype /XML", xmp, flate_data=True)
    catalog = pdf.add("<< /Type /Catalog /Pages %d 0 R /Metadata %d 0 R >>" % (pages_ref, metadata))
    info = pdf.add(
        "<< /Title (Lantern Lane Tea Room menu) /Creator (Lantern Lane Print Desk) "
        "/Producer (pdfreader example generator) "
        "/CreationDate (D:20240312091500Z) /ModDate (D:20240313161730-06'00') >>")
    return pdf.build(root=catalog, info=info)
