"""Maple Hollow Swim Club summer registration packet (all content fictional).

Story: an invented neighbourhood pool club ("Maple Hollow Swim Club", in the
invented town of Eastmere) publishes an 8-page registration packet for one
invented household. Every filled-in value is drawn by its own reusable form
XObject, the way report generators do, so the page's top-level text holds only
the printed labels.

Corner cases covered:

* Linearized layout (fast web view): the linearization parameter dictionary is
  the first object, the first-page cross-reference stream follows it, the main
  cross-reference stream is last, and ``/L /H /O /E /N /T`` and the primary
  hint stream are real. The final ``startxref`` points at the first-page
  cross-reference stream near the top of the file.
* PDF 1.7 with cross-reference streams (two sections joined by ``/Prev``,
  ``/W [1 3 1]``, PNG "Up" predictor 12) and plain objects packed into object
  streams (one per page section, ``/Type /ObjStm``).
* Hundreds of Form XObjects, one per filled-in value, with unique names per
  page (``Fm1``, ``Fm2``, ...), some nested two levels deep (address block,
  numbered rule badges), one with a ``/Matrix``, one with an empty
  ``/Resources`` dictionary, one without ``/Resources`` at all, and one form
  shared by every page.
* Fonts shared by pages and forms through indirect references, each with a
  ``/ToUnicode`` CMap: single-byte CMaps (hex strings written with inner
  spaces such as ``< 20 >``), a two-byte Identity-UCS CMap on a Type0 font
  with non-identity glyph ids, and a ZapfDingbats font decoded by name.
* Images: a Flate RGB image, a DCT (JPEG) image drawn inside a form, a 1-bit
  stencil mask; the Flate image is also reused inside a form on another page.
* Three inline images (``BI ... ID ... EI``), one of them inside a form.
* Annotations: URI links, a GoTo link and text notes.
* No interactive AcroForm: values are page content, not widgets.

Historical issues, pull requests and commits it protects:

* Issue #135 / PR #136 (commit 8f4b103): a linearized file whose trailer
  fallback ``locate_backwards_from_trailer`` raised ``TypeError`` because the
  first-page cross-reference sits at the top of the file.
* Commit 96e5f4d: CMap parsing of hex strings with inner whitespace and of
  two-byte Identity-UCS CMaps; ``text_objects()`` on form XObjects.
* Commit caa1d68 / fe3fc36: reading text from form XObjects, encoding chosen
  by font name (ZapfDingbats).
* Issue #27 (commit d7b28e9): empty or missing XObject ``/Resources``.
* Issue #23 (inline ``BI``/``EI`` images), issue #17 (DCT images).
* Performance work #168-#202 (object streams, cross-reference streams,
  decoder caches shared between pages and forms, selective resource
  resolution, page-at-a-time streaming).

Consumers: doc/examples/extract_form_text.rst, doc/persistent-index.rst,
pdfreader/parsers/test_document_regressions.py, pdfreader/test_cli.py,
pdfreader/viewer/test_decoder_reuse.py, pdfreader/viewer/test_streaming.py,
benchmarks/run.py (parse_form, render_form), benchmarks/repeat_open.py,
benchmarks/compare.py, benchmarks/expected.json, benchmarks/test_benchmarks.py
and .github/workflows/benchmarks.yml.
"""
import base64
import math
import zlib
from collections import OrderedDict

from .linearized import LinearizedDocument, ref

OUTPUT = "doc/examples/pdfs/maple-hollow-registration-packet.pdf"

PAGE_COUNT = 8
FONTS = OrderedDict([
    ("F1", "f_helv"), ("F2", "f_bold"), ("F3", "f_times"),
    ("F4", "f_cour"), ("F5", "f_cid"), ("F6", "f_zapf"),
])
SHARED_GROUPS = [
    ["f_helv", "tu_helv"], ["f_bold", "tu_bold"], ["f_times", "tu_times"],
    ["f_cour", "tu_cour"], ["f_cid", "tu_cid"], ["f_zapf"], ["footer"], ["logo"],
]
SHARED_INDEX = dict((name, i) for i, group in enumerate(SHARED_GROUPS) for name in group)
CID_SHIFT = 0x1D   # glyph id of a character = ord(char) - CID_SHIFT

JPEG_B64 = (
    "/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAoHBwgHBgoICAgLCgoLDhgQDg0NDh0VFhEYIx8l"
    "JCIfIiEmKzcvJik0KSEiMEExNDk7Pj4+JS5ESUM8SDc9Pjv/2wBDAQoLCw4NDhwQEBw7KCIo"
    "Ozs7Ozs7Ozs7Ozs7Ozs7Ozs7Ozs7Ozs7Ozs7Ozs7Ozs7Ozs7Ozs7Ozs7Ozs7Ozs7Ozv/wAAR"
    "CAAwADADAREAAhEBAxEB/8QAHwAAAQUBAQEBAQEAAAAAAAAAAAECAwQFBgcICQoL/8QAtRAA"
    "AgEDAwIEAwUFBAQAAAF9AQIDAAQRBRIhMUEGE1FhByJxFDKBkaEII0KxwRVS0fAkM2JyggkK"
    "FhcYGRolJicoKSo0NTY3ODk6Q0RFRkdISUpTVFVWV1hZWmNkZWZnaGlqc3R1dnd4eXqDhIWG"
    "h4iJipKTlJWWl5iZmqKjpKWmp6ipqrKztLW2t7i5usLDxMXGx8jJytLT1NXW19jZ2uHi4+Tl"
    "5ufo6erx8vP09fb3+Pn6/8QAHwEAAwEBAQEBAQEBAQAAAAAAAAECAwQFBgcICQoL/8QAtREA"
    "AgECBAQDBAcFBAQAAQJ3AAECAxEEBSExBhJBUQdhcRMiMoEIFEKRobHBCSMzUvAVYnLRChYk"
    "NOEl8RcYGRomJygpKjU2Nzg5OkNERUZHSElKU1RVVldYWVpjZGVmZ2hpanN0dXZ3eHl6goOE"
    "hYaHiImKkpOUlZaXmJmaoqOkpaanqKmqsrO0tba3uLm6wsPExcbHyMnK0tPU1dbX2Nna4uPk"
    "5ebn6Onq8vP09fb3+Pn6/9oADAMBAAIRAxEAPwD1CtjnCgCnf6vp+mbReXSRM3ReWbHPOBzj"
    "g81UYuWwnJLcjsdd0vUZTFa3iPJ2QgqT16AgZ6dqHCUd0JST2NCpKCgAoAp6vf8A9maVcXgX"
    "c0a/KMZG4nAz7ZIzVRjzOwpOyueWXNzNeXD3FxIZJZDlmPeu1JJWRzN3GI7xuskbFHUgqynB"
    "B9RQB6Z4a1WTV9IWeb/XRsY5DjAYjByPwI/HNcdSPLKx0Rd0a1QUFAGfrtjJqOi3NrEf3jqC"
    "o9SCCB+OMfjVQfLJMmSurHlro8btHIpR1JDKwwQfQ12nONpgek+E9Om07RFW4UpJM5lKMMFM"
    "gAA/gAfxxXHVkpS0N4KyNusywoAiubmGzt3uLiQRxRjLMe1CTbsgbscJ4g1jQtSuPMjsZ3lz"
    "hp1kEW4DgcENn8QDwK6oRnFbmEpRZX0fUtDsLwTzadcsyfNGzTLIVYe2FH4nOMDFOUZtWuEX"
    "FPY9Asr+11G3FxaTCWMkjIyMEdiDyK5WmnZmyaexYpDGu6Ro0kjBEUEszHAA9TQB5dresTaz"
    "ftM7HyVJEMZGNq/T1Pf/APVXbCKijmlK7M6rEFAFnT9QudLvFurV9rrwQejDuCO4qZRUlZjT"
    "ad0eq2d3FfWcV1AcxyqGHIyPY47joa4mrOzOhO6uZ/imaSDw3ePG21ioQnGeGYA/oTVU1eSF"
    "P4TzGu05woAKACgD0LwPNJLoLI7ZWKdkQY6DAP8AMmuSsveNqex//9k="
)


def esc(text):
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _cid_widths():
    """Approximate advance widths for glyph ids 3..0x61 (ASCII 0x20..0x7E)."""
    narrow = dict.fromkeys("ijl.,:;'!|", 250)
    narrow.update(dict.fromkeys("frt -()I", 300))
    wide = {"m": 830, "w": 720, "M": 830, "W": 940}
    out = []
    for code in range(0x20, 0x7F):
        char = chr(code)
        out.append(narrow.get(char) or wide.get(char) or (667 if char.isupper() else 556))
    return " ".join(str(w) for w in out)


def show(font, text):
    """Text-showing operand for ``text`` in font resource ``font``."""
    if font == "F5":
        return "<" + "".join("%04X" % (ord(c) - CID_SHIFT) for c in text) + ">"
    return "(" + esc(text) + ")"


def cmap(codespace, ranges, spaced=False):
    sep = " " if spaced else ""
    body = "\n".join("<%s%s%s> <%s%s%s> <%s%s%s>" % (sep, a, sep, sep, b, sep, sep, c, sep)
                     for a, b, c in ranges)
    return (
        "/CIDInit /ProcSet findresource begin\n12 dict begin\nbegincmap\n"
        "/CIDSystemInfo << /Registry (Adobe) /Ordering (UCS) /Supplement 0 >> def\n"
        "/CMapName /Adobe-Identity-UCS def\n/CMapType 2 def\n"
        "1 begincodespacerange\n<%s%s%s> <%s%s%s>\nendcodespacerange\n"
        "%d beginbfrange\n%s\nendbfrange\nendcmap\n"
        "CMapName currentdict /CMap defineresource pop\nend\nend\n"
    ) % (sep, codespace[0], sep, sep, codespace[1], sep, len(ranges), body)


class Page(object):
    """Accumulates one page's content, resources, forms and annotations."""

    def __init__(self, doc, index):
        self.doc, self.index = doc, index
        self.ops = []
        self.names = []          # object names of this page's section (physical order)
        self.xobjects = OrderedDict()
        self.fonts = set()
        self.shared_used = set()
        self.annots = []
        self.forms = 0
        self.packed_stream = "os_%d" % index
        doc.add_objstm(self.packed_stream)

    # -- plumbing -----------------------------------------------------------
    def _font_resources(self, fonts):
        for font in fonts:
            self.shared_used.add(FONTS[font])
        return "/Font << %s >> " % " ".join(
            "/%s %s" % (f, ref(FONTS[f])) for f in sorted(fonts)) if fonts else ""

    def _form(self, bbox, ops, fonts=(), xobjects=None, resources="full", matrix=None,
              shared_images=()):
        self.forms += 1
        number = self.forms
        name = "form_%d_%d" % (self.index, number)
        entries = "/Type /XObject /Subtype /Form /FormType 1 /BBox [%s]" % " ".join(
            str(v) for v in bbox)
        if matrix:
            entries += " /Matrix [%s]" % " ".join("%.4f" % v for v in matrix)
        if resources == "full":
            xo = ""
            if xobjects:
                xo = "/XObject << %s >> " % " ".join(
                    "/%s %s" % (k, ref(v)) for k, v in xobjects.items())
                for v in xobjects.values():
                    if v in SHARED_INDEX:
                        self.shared_used.add(v)
            entries += " /Resources << /ProcSet [/PDF /Text] %s%s>>" % (
                self._font_resources(fonts), xo)
        elif resources == "empty":
            entries += " /Resources << >>"
        self.doc.add_stream(name, entries, ops)
        self.names.append(name)
        self.xobjects["Fm%d" % number] = name
        return "Fm%d" % number, name

    def _place(self, key, x, y):
        self.ops.append("q 1 0 0 1 %s %s cm /%s Do Q" % (x, y, key))

    # -- page-level drawing ---------------------------------------------------
    def text(self, x, y, text, font="F1", size=10):
        self.fonts.add(font)
        self.ops.append("BT /%s %s Tf %s %s Td %s Tj ET" % (font, size, x, y, show(font, text)))

    def rule(self, x1, y, x2, width=0.5):
        self.ops.append("%s w %s %s m %s %s l S" % (width, x1, y, x2, y))

    def box(self, x, y, w, h, width=0.5):
        self.ops.append("%s w %s %s %s %s re S" % (width, x, y, w, h))

    def value(self, x, y, text, font="F1", size=10, width=None):
        """A filled-in value drawn by its own form XObject."""
        width = width or max(40, int(len(text) * size * 0.6) + 6)
        key, unused = self._form((0, 0, width, size + 6),
                                 "BT /%s %s Tf 2 4 Td %s Tj ET" % (font, size, show(font, text)),
                                 fonts=(font,))
        self._place(key, x, y)
        return key

    def group(self, x, y, width, height, children):
        """A form that only draws nested forms (children: (dx, dy, text, font))."""
        sub = {}
        ops = []
        for dx, dy, text, font in children:
            key, name = self._form(
                (0, 0, 200, 16), "BT /%s 10 Tf 2 4 Td %s Tj ET" % (font, show(font, text)),
                fonts=(font,))
            sub[key] = name
            ops.append("q 1 0 0 1 %s %s cm /%s Do Q" % (dx, dy, key))
        key, unused = self._form((0, 0, width, height), "\n".join(ops), xobjects=sub)
        self._place(key, x, y)
        return key

    def stamp(self, x, y, text, angle):
        a = math.radians(angle)
        key, unused = self._form(
            (0, 0, 120, 30),
            "1 0 0 RG 2 w 1 1 118 28 re S BT /F2 18 Tf 1 0 0 rg 12 8 Td %s Tj ET" % show("F2", text),
            fonts=("F2",),
            matrix=(math.cos(a), math.sin(a), -math.sin(a), math.cos(a), 0, 0))
        self._place(key, x, y)
        return key

    def link(self, rect, uri=None, dest_page=None, note=None):
        name = "annot_%d_%d" % (self.index, len(self.annots))
        if uri:
            body = ("<< /Type /Annot /Subtype /Link /Rect [%s] /Border [0 0 0] "
                    "/A << /S /URI /URI (%s) >> >>" % (" ".join(map(str, rect)), uri))
        elif dest_page is not None:
            body = ("<< /Type /Annot /Subtype /Link /Rect [%s] /Border [0 0 0] "
                    "/Dest [%s /Fit] >>" % (" ".join(map(str, rect)), ref("page_%d" % dest_page)))
        else:
            body = ("<< /Type /Annot /Subtype /Text /Rect [%s] /Name /Note /Open false "
                    "/Contents (%s) >>" % (" ".join(map(str, rect)), esc(note)))
        self.doc.add(name, body, packed_in=self.packed_stream)
        self.annots.append(name)

    def footer(self):
        self.shared_used.add("footer")
        self.xobjects["FmFoot"] = "footer"
        self.ops.append("q 1 0 0 1 50 24 cm /FmFoot Do Q")

    # -- finish ---------------------------------------------------------------
    def finish(self):
        index, doc = self.index, self.doc
        content = "\n".join(self.ops) + "\n"
        doc.add_stream("content_%d" % index, "", content.encode("latin-1"))
        res = "<< /ProcSet [/PDF /Text /ImageB /ImageC] %s/XObject << %s >> >>" % (
            self._font_resources(self.fonts),
            " ".join("/%s %s" % (k, ref(v)) for k, v in self.xobjects.items()))
        for v in self.xobjects.values():
            if v in SHARED_INDEX:
                self.shared_used.add(v)
        doc.add("res_%d" % index, res, packed_in=self.packed_stream)
        annots = ""
        if self.annots:
            annots = " /Annots [%s]" % " ".join(ref(a) for a in self.annots)
        doc.add("page_%d" % index,
                "<< /Type /Page /Parent %s /MediaBox [0 0 612 792] /Resources %s "
                "/Contents %s%s >>" % (ref("pages"), ref("res_%d" % index),
                                       ref("content_%d" % index), annots))
        group = ["page_%d" % index, "content_%d" % index, "res_%d" % index] + self.annots
        group += [n for n in self.names]
        return group


def _logo_pixels():
    rows = bytearray()
    for y in range(32):
        for x in range(32):
            wave = math.sin((x + 1.5 * y) / 3.0)
            blue = int(150 + 80 * wave)
            rows += bytes((30, min(255, blue - 40), min(255, blue + 40)))
    return bytes(rows)


def _signature_mask():
    # 64x16 1-bit stencil: a zig-zag "signature" scribble inside a frame
    rows = []
    for y in range(16):
        bits = [0] * 64
        bits[0] = bits[63] = 1
        if y in (0, 15):
            bits = [1] * 64
        x = 4 + (y * 3) % 56
        for dx in range(3):
            bits[min(62, x + dx)] = 1
        bits[(4 + (15 - y) * 3) % 58 + 2] = 1
        value = 0
        packed = bytearray()
        for i, bit in enumerate(bits):
            value = (value << 1) | bit
            if i % 8 == 7:
                packed.append(value)
                value = 0
        rows.append(bytes(packed))
    return b"".join(rows)


def _inline_image(x, y, size, seed):
    data = bytes(((i * 37 + seed * 91) % 200) + 20 for i in range(16))
    return (b"q %d 0 0 %d %d %d cm\nBI /W 4 /H 4 /CS /G /BPC 8 ID " % (size, size, x, y)
            + data + b"\nEI Q\n")


def build():
    doc = LinearizedDocument(version="1.7")

    # ---- shared objects: fonts, ToUnicode maps, footer form, logo ----------
    def font(name, tu, base, encoding):
        doc.add(name, "<< /Type /Font /Subtype /Type1 /BaseFont /%s /Encoding /%s "
                      "/ToUnicode %s >>" % (base, encoding, ref(tu)))

    single = [("20", "7E", "0020")]
    doc.add_stream("tu_helv", "", cmap(("00", "FF"), single, spaced=True))
    doc.add_stream("tu_bold", "", cmap(("00", "FF"), single))
    doc.add_stream("tu_times", "", cmap(("00", "FF"), [("20", "7E", "0020"),
                                                       ("A0", "FF", "00A0")], spaced=True))
    doc.add_stream("tu_cour", "", cmap(("00", "FF"), single))
    font("f_helv", "tu_helv", "Helvetica", "WinAnsiEncoding")
    font("f_bold", "tu_bold", "Helvetica-Bold", "WinAnsiEncoding")
    font("f_times", "tu_times", "Times-Roman", "WinAnsiEncoding")
    font("f_cour", "tu_cour", "Courier", "WinAnsiEncoding")
    doc.add_stream("tu_cid", "", cmap(("0000", "FFFF"), [("0003", "0061", "0020")], spaced=True))
    doc.add("f_cid", "<< /Type /Font /Subtype /Type0 /BaseFont /MapleSans-Regular "
                     "/Encoding /Identity-H /ToUnicode %s /DescendantFonts [ << /Type /Font "
                     "/Subtype /CIDFontType2 /BaseFont /MapleSans-Regular /CIDSystemInfo << "
                     "/Registry (Adobe) /Ordering (Identity) /Supplement 0 >> /DW 520 /W [3 [%s]] "
                     "/FontDescriptor << /Type /FontDescriptor /FontName /MapleSans-Regular "
                     "/Flags 32 /FontBBox [0 -200 1000 900] /ItalicAngle 0 /Ascent 800 "
                     "/Descent -200 /CapHeight 700 /StemV 80 >> >> ] >>" % (ref("tu_cid"), _cid_widths()))
    doc.add("f_zapf", "<< /Type /Font /Subtype /Type1 /BaseFont /ZapfDingbats >>")
    doc.add_stream("footer",
                   "/Type /XObject /Subtype /Form /FormType 1 /BBox [0 0 512 14] /Resources "
                   "<< /Font << /F1 %s >> >>" % ref("f_helv"),
                   "0.5 w 0 12 m 512 12 l S\nBT /F1 8 Tf 0 2 Td (Maple Hollow Swim Club | "
                   "Summer 2027 registration packet | www.example.org/maple-hollow) Tj ET\n")
    doc.add_stream("logo",
                   "/Type /XObject /Subtype /Image /Width 32 /Height 32 /ColorSpace "
                   "/DeviceRGB /BitsPerComponent 8", _logo_pixels())

    pages = []
    shared_refs = []

    def done(page):
        pages.append(page.finish())
        shared_refs.append(sorted(SHARED_INDEX[n] for n in page.shared_used))

    # ---- page 1: member registration -----------------------------------------
    p = Page(doc, 0)
    p.text(50, 740, "Maple Hollow Swim Club", "F2", 20)
    p.text(50, 718, "Summer 2027 Season - Member Registration Form", "F1", 12)
    p.rule(50, 710, 562, 1)
    p.xobjects["Im1"] = "logo"
    p.ops.append("q 40 0 0 40 522 724 cm /Im1 Do Q")
    p.shared_used.add("logo")
    rows = [
        ("Membership number", "MH-2027-00418", "F4"),
        ("Membership Expiration Date", "09/05/2027", "F4"),
        ("Plan", "Family Plus (2 adults, up to 4 swimmers)", "F1"),
        ("Household name", "Okonkwo-Lindqvist household", "F5"),
        ("Primary contact", "Tamsin Okonkwo-Lindqvist", "F5"),
        ("Secondary contact", "Reuben Okonkwo-Lindqvist", "F1"),
        ("Telephone", "555-0142", "F4"),
        ("Email", "household@example.org", "F4"),
    ]
    y = 684
    for label, val, fnt in rows:
        p.text(50, y + 4, label + ":", "F1", 10)
        p.value(215, y, val, fnt)
        y -= 22
    p.text(50, y + 4, "Home address:", "F1", 10)
    p.group(215, y - 34, 260, 52, [
        (0, 32, "14 Heron Lane", "F3"), (0, 16, "Maple Hollow, Eastmere", "F3"),
        (0, 0, "Postcode 00000", "F3")])
    y -= 62
    rows2 = [
        ("Preferred lesson group", "Otter Pups, Saturday 09:00, Lane 2", "F3"),
        ("Locker rental", "Yes - locker 37", "F1"),
        ("Season pass window", "05/29/2027 to 09/05/2027", "F4"),
        ("Guest passes", "4 per season", "F1"),
        ("Parking permit", "P-118", "F4"),
        ("Newsletter", "By email, monthly", "F1"),
        ("Referred by", "Hazelwick Neighbourhood Association", "F3"),
        ("Accessibility needs", "None reported", "F1"),
        ("Waiver signed on", "05/02/2027", "F4"),
        ("Photo consent", "Granted for club newsletter only", "F3"),
        ("Payment plan", "Three monthly instalments", "F1"),
        ("Balance due", "USD 0.00", "F4"),
        ("Front desk notes", "Prefers early lanes", "F3"),
        ("Reviewed by", "Front desk, initials JK-17", "F1"),
        ("Registration status", "APPROVED", "F2"),
    ]
    for label, val, fnt in rows2:
        p.text(50, y + 4, label + ":", "F1", 10)
        p.value(215, y, val, fnt, width=80 if fnt == "F2" else None)
        y -= 20
    # a vector-only frame form around the status, with no text at all
    key, unused = p._form((0, 0, 76, 20), "0 0.5 0 RG 1.5 w 1 1 74 18 re S")
    p._place(key, 213, y + 18)
    p.value(300, 40, "Page 1 of 8", "F1", 8)
    p.link((50, 680, 190, 696), uri="https://www.example.org/maple-hollow/plans")
    p.link((50, 40, 140, 52), dest_page=5)
    p.footer()
    done(p)

    # ---- page 2: swimmers -------------------------------------------------------
    p = Page(doc, 1)
    p.text(50, 740, "Swimmers in the household", "F2", 16)
    p.text(50, 722, "Skill levels follow the club ladder: Minnow, Otter Pup, Otter, Pike, Marlin.",
           "F3", 10)
    heads = ["Name", "Age", "Level", "Lesson group", "Swims 25 m", "Medical flag"]
    xs = [50, 190, 240, 310, 440, 500]
    for h, x in zip(heads, xs):
        p.text(x, 692, h, "F2", 9)
    p.rule(50, 686, 562, 0.8)
    swimmers = [
        ("Iris Okonkwo-Lindqvist", "9", "Otter", "Sat 10:00, Lane 3", "4", "none"),
        ("Jonah Okonkwo-Lindqvist", "6", "Otter Pup", "Sat 09:00, Lane 2", "4", "asthma"),
        ("Mabel Okonkwo-Lindqvist", "3", "Minnow", "Sun 11:00, Shallow", "8", "none"),
    ]
    y = 662
    for row in swimmers:
        for col, (val, x) in enumerate(zip(row, xs)):
            if col == 4:
                p.fonts.add("F6")
                p.shared_used.add("f_zapf")
                key, unused = p._form((0, 0, 20, 16), "BT /F6 12 Tf 2 3 Td (%s) Tj ET" % val,
                                      fonts=("F6",))
                p._place(key, x, y)
            else:
                p.value(x, y, val, "F1", 9, width=130 if col in (0, 3) else None)
        y -= 26
    p.text(50, 560, "Photo on file (primary swimmer):", "F1", 10)
    doc.add_stream("photo", "/Type /XObject /Subtype /Image /Width 48 /Height 48 /ColorSpace "
                            "/DeviceRGB /BitsPerComponent 8 /Filter /DCTDecode",
                   base64.b64decode("".join(JPEG_B64)), flate_data=False)
    key, unused = p._form((0, 0, 60, 60), "q 56 0 0 56 2 2 cm /Im2 Do Q",
                          xobjects={"Im2": "photo"})
    p.names.append("photo")
    p._place(key, 230, 530)
    p.text(50, 480, "Consent checkboxes (printed as tiny inline images):", "F1", 10)
    p.ops.append(_inline_image(50, 456, 14, 1).decode("latin-1"))
    p.text(70, 459, "Lessons recorded for coaching review", "F3", 9)
    p.ops.append(_inline_image(50, 436, 14, 2).decode("latin-1"))
    p.text(70, 439, "Results shared with the swim-meet team", "F3", 9)
    p.value(50, 390, "Level changes are confirmed by the head coach each month.", "F3", 10)
    p.value(300, 40, "Page 2 of 8", "F1", 8)
    p.link((50, 390, 380, 406), uri="https://www.example.org/maple-hollow/levels")
    p.footer()
    done(p)

    # ---- page 3: contacts ------------------------------------------------------------
    p = Page(doc, 2)
    # header form that draws the shared logo inside a form, plus an inline image
    inline = _inline_image(180, 14, 10, 3)
    key, unused = p._form((0, 0, 200, 40),
                          b"q 36 0 0 36 2 2 cm /Im1 Do Q\n".decode("latin-1") +
                          "BT /F2 12 Tf 46 22 Td (Emergency contacts) Tj ET\n" +
                          inline.decode("latin-1"),
                          fonts=("F2",), xobjects={"Im1": "logo"})
    p._place(key, 50, 720)
    heads = ["Name", "Relationship", "Telephone", "May collect swimmer"]
    xs = [50, 200, 330, 430]
    for h, x in zip(heads, xs):
        p.text(x, 690, h, "F2", 9)
    p.rule(50, 684, 562, 0.8)
    contacts = [
        ("Priya Nandakumar", "Neighbour", "555-0173", "Yes"),
        ("Osric Thornbury", "Grandfather", "555-0118", "Yes"),
        ("Linnea Valderrama", "Family friend", "555-0151", "With a call"),
    ]
    y = 660
    for row in contacts:
        for val, x in zip(row, xs):
            p.value(x, y, val, "F1", 10)
        y -= 24
    p.text(50, 560, "Medical information", "F2", 12)
    notes = [
        "Jonah: asthma. Reliever inhaler is kept in the front-desk first-aid box.",
        "Iris: no known conditions. Mabel: no known conditions.",
        "Allergies: pollen (household). No food allergies reported.",
        "Family doctor: Eastmere Family Practice, 555-0100.",
    ]
    y = 536
    for line in notes:
        p.value(50, y, line, "F3", 10, width=500)
        y -= 22
    p.value(300, 40, "Page 3 of 8", "F1", 8)
    p.link((400, 470, 420, 490), note="Front desk: ask for an updated inhaler label before July.")
    p.footer()
    done(p)

    # ---- page 4: lesson schedule -------------------------------------------------------
    p = Page(doc, 3)
    p.text(50, 740, "Saturday and Sunday lesson schedule", "F2", 16)
    heads = ["Time", "Group", "Lane", "Coach"]
    xs = [50, 140, 330, 400]
    for h, x in zip(heads, xs):
        p.text(x, 710, h, "F2", 9)
    p.rule(50, 704, 562, 0.8)
    slots = [
        ("Sat 08:00", "Minnow Splash", "Shallow", "Coach Amara"),
        ("Sat 09:00", "Otter Pups", "Lane 2", "Coach Dmitri"),
        ("Sat 10:00", "Otters", "Lane 3", "Coach Amara"),
        ("Sat 11:00", "Pikes", "Lane 4", "Coach Ngozi"),
        ("Sun 10:00", "Marlins", "Lane 5", "Coach Dmitri"),
        ("Sun 11:00", "Minnow Splash", "Shallow", "Coach Ngozi"),
        ("Sun 12:00", "Open practice", "Lanes 1-6", "Lifeguard on duty"),
    ]
    y = 680
    for row in slots:
        for val, x in zip(row, xs):
            p.value(x, y, val, "F1", 10, width=150 if x == 140 else None)
        y -= 24
    p.value(50, 490, "Pool closes for thunderstorms; check the board at the front desk.",
            "F3", 10, width=420)
    p.link((50, 490, 470, 506), uri="https://www.example.org/maple-hollow/weather")
    p.value(300, 40, "Page 4 of 8", "F1", 8)
    p.footer()
    done(p)

    # ---- page 5: fees ------------------------------------------------------------
    p = Page(doc, 4)
    p.text(50, 740, "Fees and payment", "F2", 16)
    for h, x in zip(["Item", "Quantity", "Amount (USD)"], [50, 330, 460]):
        p.text(x, 710, h, "F2", 9)
    p.rule(50, 704, 562, 0.8)
    fees = [
        ("Family Plus season membership", "1", "480.00"),
        ("Extra swimmer (third child)", "1", "40.00"),
        ("Locker 37, season rental", "1", "35.00"),
        ("Guest passes (4 included)", "4", "0.00"),
        ("Parking permit P-118", "1", "25.00"),
        ("Lifeguard fund donation", "1", "20.00"),
        ("Early-registration discount", "1", "-60.00"),
        ("Payments received to date", "3", "-540.00"),
    ]
    y = 680
    for row in fees:
        for val, x in zip(row, [50, 330, 460]):
            p.value(x, y, val, "F4" if x == 460 else "F1", 10,
                    width=240 if x == 50 else None)
        y -= 22
    p.rule(50, y + 18, 562, 0.8)
    p.text(330, y, "Balance due:", "F2", 11)
    p.value(460, y - 4, "0.00", "F4", 11)
    p.stamp(380, 420, "PAID", 15)
    p.value(50, 400, "Pay online or at the front desk. Receipts are emailed.", "F3", 10, width=300)
    p.link((50, 400, 350, 416), uri="https://www.example.org/maple-hollow/pay")
    p.value(300, 40, "Page 5 of 8", "F1", 8)
    p.footer()
    done(p)

    # ---- page 6: pool rules ------------------------------------------------------
    p = Page(doc, 5)
    p.text(50, 740, "Pool rules", "F2", 16)
    rules = [
        ("Shower before entering the water.", "Rinse for at least ten seconds."),
        ("Walk on the pool deck.", "Wet tiles are slippery."),
        ("Children under 8 need an adult in the water.", "Within arm's reach."),
        ("No diving in the shallow end.", "Dive only where marked."),
        ("Follow lifeguard whistles.", "One long blast means everyone out."),
        ("Swim diapers are required for toddlers.", "Available at the front desk."),
        ("Glass is not allowed on the deck.", "Use the plastic cups provided."),
        ("Lightning means everyone leaves the water.", "Wait 30 minutes after thunder."),
        ("Keep lanes clear during lessons.", "Open lanes are posted each day."),
        ("Be kind and share the pool.", "Everyone was a beginner once."),
    ]
    y = 700
    for number, (head, tail) in enumerate(rules, 1):
        # a rule form: two TJ-kerned lines plus a nested numbered badge form
        p.fonts.add("F1")
        badge_key, badge = p._form(
            (0, 0, 20, 20),
            "0.2 0.4 0.7 RG 1 1 18 18 re S\n" +
            "BT /F2 10 Tf 0 g 6 6 Td %s Tj ET" % show("F2", str(number)), fonts=("F2",))
        ops = ("q 1 0 0 1 0 6 cm /%s Do Q\n" % badge_key +
               "BT /F1 10 Tf 28 12 Td [(%s) -120 (%s)] TJ ET\n" % (esc(head[:-1]), esc(head[-1:])) +
               "BT /F3 9 Tf 28 0 Td %s Tj ET" % show("F3", tail))
        key, unused = p._form((0, 0, 500, 30), ops, fonts=("F1", "F3"),
                              xobjects={badge_key: badge})
        p._place(key, 50, y)
        y -= 40
    p.value(300, 40, "Page 6 of 8", "F1", 8)
    p.link((50, 290, 250, 306), uri="https://www.example.org/maple-hollow/rules")
    p.footer()
    done(p)

    # ---- page 7: volunteer shifts -------------------------------------------------------
    p = Page(doc, 6)
    p.text(50, 740, "Volunteer shift sign-up", "F2", 16)
    p.text(50, 722, "Each household covers two shifts per season.", "F3", 10)
    xs = [50, 150, 300, 440]
    for h, x in zip(["Date", "Shift", "Volunteer", "Status"], xs):
        p.text(x, 696, h, "F2", 9)
    p.rule(50, 690, 562, 0.8)
    shifts = [
        ("06/12/2027", "Opening-day cookout", "Tamsin O.-L.", "Confirmed"),
        ("06/19/2027", "Lane-rope setup", "Reuben O.-L.", "Confirmed"),
        ("07/04/2027", "Holiday relay marshal", "Open", "Needed"),
        ("07/17/2027", "Lost-and-found table", "Priya N.", "Confirmed"),
        ("08/07/2027", "Swim-meet timekeeper", "Open", "Needed"),
        ("08/21/2027", "Snack stand", "Osric T.", "Tentative"),
        ("09/05/2027", "Closing-day cleanup", "Open", "Needed"),
    ]
    y = 666
    for row in shifts:
        for val, x in zip(row, xs):
            p.value(x, y, val, "F1", 10, width=140 if x == 150 else None)
        y -= 24
    p.value(300, 40, "Page 7 of 8", "F1", 8)
    p.link((50, 480, 300, 496), uri="https://www.example.org/maple-hollow/volunteer")
    p.footer()
    done(p)

    # ---- page 8: consent and signatures -----------------------------------------------------
    p = Page(doc, 7)
    p.text(50, 740, "Consent and signatures", "F2", 16)
    statements = [
        "I have read the pool rules and agree to follow them.",
        "I understand that lifeguards may ask swimmers to leave the water.",
        "I confirm the contact and medical details in this packet are accurate.",
        "I will tell the front desk about any change before the next lesson.",
    ]
    y = 700
    for s in statements:
        p.value(50, y, s, "F3", 10, width=480)
        y -= 26
    p.text(50, 560, "Signed:", "F1", 10)
    doc.add_stream("sigbox", "/Type /XObject /Subtype /Image /Width 64 /Height 16 "
                             "/ImageMask true /BitsPerComponent 1 /Decode [1 0]",
                   _signature_mask())
    p.xobjects["Im3"] = "sigbox"
    p.names.append("sigbox")
    p.ops.append("q 128 0 0 32 120 548 cm /Im3 Do Q")
    p.text(50, 520, "Printed name:", "F1", 10)
    p.value(120, 516, "Tamsin Okonkwo-Lindqvist", "F5", 10)
    p.text(50, 496, "Date:", "F1", 10)
    p.value(120, 492, "05/02/2027", "F4", 10)
    p.ops.append(_inline_image(400, 540, 24, 4).decode("latin-1"))
    p.text(430, 546, "Office stamp area", "F1", 8)
    # forms without usable resources: empty /Resources and none at all
    key, unused = p._form((0, 0, 200, 8), "0.6 g 0 0 200 8 re f", resources="empty")
    p._place(key, 50, 470)
    key, unused = p._form((0, 0, 200, 8), "0.3 G 0 4 m 200 4 l S", resources="none")
    p._place(key, 50, 456)
    # one large form holding a whole block of running text (many text runs)
    terms = [
        "Club terms in brief (fictional sample text)",
        "1. Membership runs from the opening weekend to the closing weekend of the season.",
        "2. Lessons are offered to members only; guests may swim on guest passes.",
        "3. The club may close the pool at any time for weather, repairs or water testing.",
        "4. Lost property is kept at the front desk for thirty days and then donated.",
        "5. Swim-meet photographs may be published in the club newsletter with consent.",
        "6. Refunds are available until the second Saturday of the season, less a small fee.",
        "7. Volunteer hours are tracked by the front desk and confirmed by email.",
        "8. The board of the club may update these terms with fourteen days of notice.",
        "9. Questions can be sent to the front desk at frontdesk@example.org.",
        "10. Emergency telephone for the pool deck: 555-0199.",
    ]
    ops = []
    for line_number, line in enumerate(terms):
        font = "F2" if line_number == 0 else "F3"
        size = 11 if line_number == 0 else 9
        ops.append("BT /%s %d Tf 0 %d Td [(%s) 60 (%s)] TJ ET" % (
            font, size, 150 - line_number * 13, esc(line[:12]), esc(line[12:])))
    key, unused = p._form((0, 0, 500, 160), "\n".join(ops), fonts=("F2", "F3"))
    p._place(key, 50, 230)
    p.value(300, 40, "Page 8 of 8", "F1", 8)
    p.link((400, 500, 420, 520), note="Signed originals are kept in the front-desk cabinet.")
    p.link((50, 420, 260, 436), uri="https://www.example.org/maple-hollow/contact")
    p.footer()
    done(p)

    # ---- document-level objects -------------------------------------------------------------
    doc.add_objstm("os_doc")
    doc.add("info", "<< /Title (Maple Hollow Swim Club - Summer 2027 Registration Packet) "
                    "/Author (Maple Hollow Swim Club, a fictional organisation) "
                    "/Subject (Fictional example document for the pdfreader test suite) "
                    "/Creator (scripts/example_pdfs/swim_club_packet.py) "
                    "/CreationDate (D:20270101000000Z) >>", packed_in="os_doc")
    doc.add("pages", "<< /Type /Pages /Count %d /Kids [%s] >>" % (
        PAGE_COUNT, " ".join(ref("page_%d" % i) for i in range(PAGE_COUNT))))
    doc.add("catalog", "<< /Type /Catalog /Pages %s /PageLayout /SinglePage /Lang (en-US) "
                       "/ViewerPreferences << /DisplayDocTitle true >> >>" % ref("pages"))

    first = [n for n in pages[0] if n not in sum(SHARED_GROUPS, [])]
    return doc.build(
        pages=[first] + pages[1:],
        shared=SHARED_GROUPS,
        catalog_names=["catalog", "pages"],
        root="catalog", info="info", doc_names=["info"],
        file_id_seed=b"maple-hollow-registration-packet-2027",
        shared_refs=shared_refs,
        content_names=["content_%d" % i for i in range(PAGE_COUNT)],
    )
