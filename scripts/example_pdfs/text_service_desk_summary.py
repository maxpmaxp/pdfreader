"""Weekly service desk summary of a fictional library network (text sample).

Story: "Marrowvale Community Library Network" publishes a four page weekly
summary of its IT service desk: a front page with key facts, a chart and a
short narrative, followed by a ticket table and closing notes. Every
organisation, person, address and number in it is invented.

Corner cases covered (what pdfreader must cope with on text-heavy pages):

* Report-generator style content: every visual fragment is its own
  ``q <clip> re W n BT /F Tf rg TL Td (...) Tj T* ET Q`` block, so a page holds
  hundreds of one-string text objects (``canvas.strings`` and
  ``canvas.grouped_strings`` have one entry per block, ``text_content`` has a
  ``BT``/``ET`` pair for each).
* Small-caps headings split into several runs ("S", "ERVICE ", "D", "ESK"),
  so words are fragmented across ``strings`` entries.
* Label / value pairs ("(REPORTING TEAM *)" followed by the value) that
  documentation parses out of ``canvas.text_content``.
* ``TJ`` arrays with kerning numbers (they must not add spaces) and a
  numeric-only ``TJ`` array (no entry in ``grouped_strings``).
* Positioning with ``Td``, ``TD``, ``Tm`` (rotated sidebar labels), ``T*``,
  ``'`` plus ``Tc``/``Tw``/``Tz``/``Ts``/``Tr`` state operators.
* Several non-embedded fonts: Helvetica and Helvetica-Bold (WinAnsi), Times
  with an ``/Encoding /Differences`` array, Courier-Bold whose codes 1 and 2
  are only meaningful through a ``/ToUnicode`` CMap, and a Type0 ``Identity-H``
  font (hex strings, two-byte codes, ``/ToUnicode``).
* A header and footer (drawn last on each page) repeated on every page (identical strings on all
  pages), and the same table layout over several pages.
* Images between text: a Flate RGB logo and a DCT (JPEG) chart on page 1,
  small Flate icons shared by table rows, and an inline image (``BI``/``ID``/
  ``EI``) in the legend.
* Q/q nesting: clipping inside a saved state inside another saved state.

Historical issues this protects (maxpmaxp/pdfreader):

* #40 table pages: ``canvas.strings`` must contain the cells of every table on
  the page, in content-stream order.
* #38 header/footer text interleaves with body text and repeats per page.
* #62 / BT-ET handling: a very large number of balanced ``BT``/``ET`` pairs
  must not leave the bracket stack in a bad state.
* #77 / #81: Identity-H Type0 fonts and ToUnicode driven decoding (no
  ``(cid:NN)`` output).
* #150 ``grouped_strings`` (one entry per ``Tj``/``TJ``; kerning adds no
  spaces; numeric-only arrays add nothing).
* Commits 9afcc01 / 57b3fd9: the original text-extraction sample and the
  "extract texts" documentation.

Consumers: doc/examples/extract_page_text.rst, doc/examples/task-recipes.rst,
doc/examples/document_vs_viewer.rst, doc/images.rst, and the page screenshot
doc/examples/img/example-text-service-desk.png.

The only binary blob is the chart JPEG, produced once with Pillow and embedded
below as base64, so this module needs only the standard library and is
byte-for-byte reproducible.
"""
import base64
import struct
import zlib

from scripts.example_pdfs.writer import PDFBuilder

OUTPUT = "doc/examples/pdfs/example-text-service-desk.pdf"

PAGE_W, PAGE_H = 612, 792
PAGES = 4

_CHART_JPEG_B64 = (
    "/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAkGBwgHBgkIBwgKCgkLDRYPDQwMDRsUFRAWIB0iIiAd"
    "Hx8kKDQsJCYxJx8fLT0tMTU3Ojo6Iys/RD84QzQ5Ojf/2wBDAQoKCg0MDRoPDxo3JR8lNzc3Nzc3"
    "Nzc3Nzc3Nzc3Nzc3Nzc3Nzc3Nzc3Nzc3Nzc3Nzc3Nzc3Nzc3Nzc3Nzc3Nzf/wAARCAC0AUADASIA"
    "AhEBAxEB/8QAHwAAAQUBAQEBAQEAAAAAAAAAAAECAwQFBgcICQoL/8QAtRAAAgEDAwIEAwUFBAQA"
    "AAF9AQIDAAQRBRIhMUEGE1FhByJxFDKBkaEII0KxwRVS0fAkM2JyggkKFhcYGRolJicoKSo0NTY3"
    "ODk6Q0RFRkdISUpTVFVWV1hZWmNkZWZnaGlqc3R1dnd4eXqDhIWGh4iJipKTlJWWl5iZmqKjpKWm"
    "p6ipqrKztLW2t7i5usLDxMXGx8jJytLT1NXW19jZ2uHi4+Tl5ufo6erx8vP09fb3+Pn6/8QAHwEA"
    "AwEBAQEBAQEBAQAAAAAAAAECAwQFBgcICQoL/8QAtREAAgECBAQDBAcFBAQAAQJ3AAECAxEEBSEx"
    "BhJBUQdhcRMiMoEIFEKRobHBCSMzUvAVYnLRChYkNOEl8RcYGRomJygpKjU2Nzg5OkNERUZHSElK"
    "U1RVVldYWVpjZGVmZ2hpanN0dXZ3eHl6goOEhYaHiImKkpOUlZaXmJmaoqOkpaanqKmqsrO0tba3"
    "uLm6wsPExcbHyMnK0tPU1dbX2Nna4uPk5ebn6Onq8vP09fb3+Pn6/9oADAMBAAIRAxEAPwD2yiii"
    "pAKKKKACiue8R6bYXOraFJc2NtM8l8yO0kKsWUW85AJI5GQDj2rMtNWnEz28uopp8ccswtgtuhFw"
    "wupU8vbjJ2qiDC4Y785pgdpRXA2ur39pbalHERD5V1cmBXA2zK144kl3YOPLB6Y46kEEUt9qOoPY"
    "WV0+rRr5WoypFcxkSRuPsshXcRGocb/l+Vec4GWGaAO9orkbbWriTSYnfUWWP7f5FxfnymESeWWy"
    "HA2MC21d20Y3YIyKoN4g1EvcA6psmislls4PKT/Tn86dVPIz86pHwuPvZGKAO9orhINf1h9K1S6e"
    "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"
)


def _pdf_string(text):
    raw = text.encode("cp1252") if isinstance(text, str) else text
    raw = raw.replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")
    return b"(" + raw + b")"


def _num(value):
    text = ("%.3f" % value).rstrip("0").rstrip(".")
    return text if text not in ("", "-0") else "0"


class Content(object):
    """Collects content stream operators for one page."""

    def __init__(self):
        self.parts = []

    def raw(self, text):
        self.parts.append(text.encode("latin-1") if isinstance(text, str) else text)

    def run(self, font, size, x, y, text, color="0 0 0", clip_w=None, clip_h=None):
        """One clipped single-string text object: the report generator idiom."""
        if clip_w is None:
            clip_w = max(8.0, 0.66 * size * len(text) + 4)
        if clip_h is None:
            clip_h = size * 1.2
        self.raw("q\n%s %s %s %s re\nW\nn\nBT\n/%s %s Tf\n%s rg\n314.172 TL\n%s %s Td\n"
                 % (_num(x - 1), _num(y - 0.25 * size), _num(clip_w), _num(clip_h),
                    font, _num(size), color, _num(x), _num(y)))
        self.parts.append(_pdf_string(text) + b" Tj\nT*\nET\nQ\n")

    def hexrun(self, font, size, x, y, text):
        """Same idiom with a two-byte hex string (Type0 Identity-H font)."""
        hexed = "".join("%04X" % ord(c) for c in text)
        self.raw("q\nBT\n/%s %s Tf\n0 0 0 rg\n%s %s Td\n<%s> Tj\nET\nQ\n"
                 % (font, _num(size), _num(x), _num(y), hexed))

    def smallcaps(self, font, big, small, x, y, text, color="0 0 0"):
        """Words in small capitals: a large first letter, then smaller capitals."""
        cursor = x
        for word in text.split(" "):
            self.run(font, big, cursor, y, word[0].upper(), color)
            cursor += 0.72 * big
            rest = word[1:].upper() + " "
            self.run(font, small, cursor, y, rest, color)
            cursor += 0.68 * small * len(rest)

    def rect(self, x, y, w, h, gray):
        self.raw("%s g\n%s %s %s %s re\nf\n0 g\n" % (gray, _num(x), _num(y), _num(w), _num(h)))

    def line(self, x1, y1, x2, y2, width=0.5):
        self.raw("0 0 0 RG\n%s w\n[] 0 d\n%s %s m\n%s %s l\nS\n"
                 % (_num(width), _num(x1), _num(y1), _num(x2), _num(y2)))

    def image(self, name, x, y, w, h):
        self.raw("q\n%s 0 0 %s %s %s cm\n/%s Do\nQ\n" % (_num(w), _num(h), _num(x), _num(y), name))

    def bytes(self):
        return b"".join(self.parts)


# -- images --------------------------------------------------------------

def _logo_pixels():
    """200 x 48 RGB logo: a navy band with a stylised open book."""
    width, height = 200, 48
    rows = bytearray()
    for y in range(height):
        for x in range(width):
            pixel = (38, 74, 122)
            if 10 <= x < 90 and 8 <= y < 40:
                pixel = (240, 236, 222)
                if abs(x - 50) < 2:
                    pixel = (38, 74, 122)
                elif y % 7 == 3 and abs(x - 50) > 6:
                    pixel = (150, 160, 175)
            elif 100 <= x < 190 and 12 <= y < 16:
                pixel = (240, 236, 222)
            elif 100 <= x < 160 and 24 <= y < 27:
                pixel = (196, 160, 80)
            rows += bytes(pixel)
    return width, height, bytes(rows)


def _icon_pixels(color):
    """12 x 12 RGB status icon: a filled disc in the given colour."""
    size = 12
    rows = bytearray()
    for y in range(size):
        for x in range(size):
            inside = (x - 5.5) ** 2 + (y - 5.5) ** 2 <= 25
            rows += bytes(color if inside else (255, 255, 255))
    return size, size, bytes(rows)


# -- document data -------------------------------------------------------

BRANCHES = ["Northgate", "Harbourside", "Old Mill", "Elm Court", "Kestrel Hill"]
CATEGORIES = ["Printing", "Wi-Fi", "Catalogue", "Self-checkout", "Accounts", "Kiosk"]
SUMMARIES = [
    "Receipt printer jams on second page",
    "Wi-Fi drops in reading room",
    "Catalogue search returns no results",
    "Self-checkout rejects valid cards",
    "Password reset for volunteer account",
    "Kiosk screen frozen at login",
    "Label printer prints blank labels",
    "Slow sign-in on public computers",
    "Barcode scanner not detected",
    "Overdue notice template missing logo",
    "Projector in meeting room flickers",
    "Request to add a second monitor",
]


def _tickets():
    rows = []
    for n in range(72):
        rows.append({
            "id": "SD-%04d" % (4101 + n * 3),
            "opened": "2031-02-%02d" % (10 + (n * 5) % 7),
            "branch": BRANCHES[(n * 3) % len(BRANCHES)],
            "category": CATEGORIES[(n * 5) % len(CATEGORIES)],
            "summary": SUMMARIES[(n * 7) % len(SUMMARIES)],
            "closed": (n % 4) != 2,
            "hours": "%d.%d" % (n % 5 + 1, (n * 3) % 10),
            "priority": n % 3,
        })
    return rows


TICKETS = _tickets()
ROWS_PER_PAGE = {1: 28, 2: 28}  # table rows on page index 1 and 2 (page 0 is the front)


def _frame(c, page_no):
    """Header, sidebar and footer repeated on every page."""
    c.rect(17.5, 560, 8.64, 190, "0.15")
    c.raw("q\n17.5 560 8.64 190 re\nW\nn\nBT\n/F2 6 Tf\n1 1 1 rg\n628.344 TL\n"
          "0 1 -1 0 24 580 Tm\n(SERVICE DESK  /  WEEKLY SUMMARY) Tj\nT*\nET\nQ\n")
    c.run("F1", 7, 40, 770, "Marrowvale Community Library Network", "0.3 0.3 0.3")
    c.run("F1", 7, 440, 770, "Weekly Service Desk Summary", "0.3 0.3 0.3")
    c.line(40, 764, 572, 764)
    c.line(40, 52, 572, 52)
    c.run("F1", 7, 40, 40, "Prepared for internal review. All data is fictional.", "0.3 0.3 0.3")
    c.run("F1", 7, 470, 40, "Page %d of %d" % (page_no, PAGES), "0.3 0.3 0.3")
    c.run("F1", 6, 40, 30, "service-desk@example.org   +1 555 0100", "0.4 0.4 0.4")


def _front_page():
    c = Content()
    c.image("Im1", 40, 715, 150, 36)
    # Title: kerned TJ array plus a small-caps split title
    c.raw("BT\n/F2 20 Tf\n0.1 0.2 0.4 rg\n40 685 Td\n"
          "[(W) 80 (eekly ) -20 (Ser) 30 (vice ) -20 (Desk ) 40 (Summary)] TJ\nET\n")
    c.smallcaps("F2", 9, 7, 40, 666, "Week Seven Report")
    c.raw("BT\n/F3 10 Tf\n40 650 Td\n10 TL\n"
          + "(Prepared by the Branch Systems Team for the \\001nance and ) Tj\n"
          "(operations committee. The \\001gures below cover one week.) '\nET\n")
    # label/value fields
    fields = [
        ("REPORT NUMBER *", "WK-2031-07", 40, 605),
        ("REPORTING TEAM *", "Branch Systems Team", 200, 605),
        ("REPORT WEEK", "10 to 16 February 2031", 380, 605),
        ("OVERALL STATUS CODE", "2", 40, 575),
        ("TICKETS OPENED", "253", 280, 575),
        ("TICKETS CLOSED", "231", 400, 575),
    ]
    for label, value, x, y in fields:
        c.run("F1", 6, x, y + 12, label, "0.35 0.35 0.35")
        c.run("F2", 9, x, y, value)
    c.line(40, 563, 572, 563)
    c.image("Im2", 40, 372, 320, 180)
    c.run("F1", 7, 40, 358, "Figure 1. Tickets opened per day (JPEG image, 320 x 180).", "0.3 0.3 0.3")
    # legend with an inline image and state operators
    c.raw("q\n20 0 0 20 380 540 cm\nBI\n/W 4\n/H 4\n/CS /G\n/BPC 8\n/F /AHx\nID\n"
          "00 40 80 C0 40 80 C0 FF 80 C0 FF 40 C0 FF 40 00>\nEI\nQ\n")
    c.run("F1", 7, 406, 546, "Legend: status code 1 = good, 3 = critical (inline 4 x 4 swatch)", "0.3 0.3 0.3")
    # text state operators
    c.raw("BT\n/F1 8 Tf\n0.5 Tc\n6 Tw\n90 Tz\n2 Ts\n1 Tr\n380 500 Td\n(Spaced out sample line) Tj\n"
          "0 Tc\n0 Tw\n100 Tz\n0 Ts\n0 Tr\n0 -14 TD\n(Continued with TD) Tj\nT*\nET\n")
    c.raw("BT\n/F1 8 Tf\n380 470 Td\n[-1000 -500] TJ\nET\n")
    # narrative lines using the ' operator
    c.raw("BT\n/F3 10 Tf\n12 TL\n40 330 Td\n(Highlights of the week) Tj\n"
          "(1. Printing faults at Old Mill were traced to a worn feed roller.) '\n"
          "(2. The Wi-Fi controller at Harbourside was replaced on Thursday.) '\n"
          "(3. Self-checkout card errors dropped after the firmware update.) '\n"
          "(4. Weekend volume stayed low, as expected.) '\nET\n")
    # a status table: Courier-Bold marks via ToUnicode (code 1 = tick, 2 = cross)
    c.run("F2", 8, 40, 250, "Branch checks")
    for i, (branch, ok) in enumerate(zip(BRANCHES, (1, 1, 2, 1, 2))):
        y = 234 - i * 16
        c.run("F1", 8, 40, y, branch)
        c.raw("q\nBT\n/F4 9 Tf\n150 %d Td\n(\\00%d) Tj\nET\nQ\n" % (y, ok))
        c.hexrun("F5", 8, 190, y, "CHK-%02d" % (i + 1))
    _frame(c, 1)
    return c.bytes()


def _table_page(page_no, first, count):
    c = Content()
    c.smallcaps("F2", 12, 9, 40, 735, "Ticket register")
    c.run("F1", 7, 40, 718, "Page %d lists tickets %s to %s." %
          (page_no, TICKETS[first]["id"], TICKETS[first + count - 1]["id"]), "0.3 0.3 0.3")
    xs = [40, 100, 170, 235, 305, 455, 500, 540]
    heads = ["TICKET", "OPENED", "BRANCH", "CATEGORY", "SUMMARY", "CLOSED", "HOURS"]
    y = 700
    c.rect(40, y - 4, 532, 14, "0.88")
    for x, head in zip(xs, heads):
        c.run("F2", 7, x, y, head)
    for i in range(count):
        t = TICKETS[first + i]
        y = 686 - i * 22.5
        if i % 2:
            c.rect(40, y - 6, 532, 20, "0.95")
        c.hexrun("F5", 7.5, xs[0], y, t["id"])
        c.run("F1", 7.5, xs[1], y, t["opened"])
        c.run("F1", 7.5, xs[2], y, t["branch"])
        c.run("F1", 7.5, xs[3], y, t["category"])
        c.run("F1", 7.5, xs[4], y, t["summary"], clip_w=148)
        c.raw("q\nBT\n/F4 8 Tf\n%s %s Td\n(\\00%d) Tj\nET\nQ\n" % (xs[5], _num(y), 1 if t["closed"] else 2))
        c.run("F1", 7.5, xs[6], y, t["hours"])
        c.image("Ip%d" % (t["priority"] + 1), xs[7] + 14, y - 3, 8, 8)
    c.line(40, 696 - count * 22.5, 572, 696 - count * 22.5)
    _frame(c, page_no)
    return c.bytes()


def _notes_page():
    c = Content()
    c.smallcaps("F2", 12, 9, 40, 735, "Notes and follow ups")
    rows = TICKETS[56:]
    c.run("F1", 7, 40, 718, "Remaining tickets of the week and closing notes.", "0.3 0.3 0.3")
    xs = [40, 100, 170, 235, 305, 455, 500]
    y = 700
    for x, head in zip(xs, ["TICKET", "OPENED", "BRANCH", "CATEGORY", "SUMMARY", "CLOSED", "HOURS"]):
        c.run("F2", 7, x, y, head)
    for i, t in enumerate(rows):
        y = 686 - i * 22.5
        c.hexrun("F5", 7.5, xs[0], y, t["id"])
        c.run("F1", 7.5, xs[1], y, t["opened"])
        c.run("F1", 7.5, xs[2], y, t["branch"])
        c.run("F1", 7.5, xs[3], y, t["category"])
        c.run("F1", 7.5, xs[4], y, t["summary"], clip_w=148)
        c.raw("q\nBT\n/F4 8 Tf\n%s %s Td\n(\\00%d) Tj\nET\nQ\n" % (xs[5], _num(y), 1 if t["closed"] else 2))
        c.run("F1", 7.5, xs[6], y, t["hours"])
    # positioned with Tm, scaled and rotated slightly, nested q inside q
    c.raw("q\nq\n40 290 532 40 re\nW\nn\nBT\n/F2 14 Tf\n0.1 0.2 0.4 rg\n"
          "1 0 0.2 1 44 305 Tm\n[(Totals) -250 (72 ) 120 (tickets, ) -80 (54 ) 60 (closed)] TJ\nET\nQ\nQ\n")
    c.raw("BT\n/F3 10 Tf\n11 TL\n40 262 Td\n(Follow ups) Tj\n"
          "(Order two spare feed rollers for the Old Mill printer.) '\n"
          "(Review Wi-Fi coverage in the Harbourside reading room.) '\n"
          "(Schedule firmware checks for every self-checkout unit.) '\n"
          "(Questions: service-desk@example.org or +1 555 0100.) '\nET\n")
    c.run("F2", 8, 40, 190, "Prepared by")
    c.run("F1", 8, 40, 176, "Duty Coordinator, Branch Systems Team")
    _frame(c, 4)
    return c.bytes()


# -- assembly ------------------------------------------------------------

def _to_unicode_cmap(entries, ranges=(), width=4):
    lines = ["/CIDInit /ProcSet findresource begin", "12 dict begin", "begincmap",
             "/CIDSystemInfo << /Registry (Adobe) /Ordering (UCS) /Supplement 0 >> def",
             "/CMapName /Adobe-Identity-UCS def", "/CMapType 2 def",
             "1 begincodespacerange", "<%s> <%s>" % ("0" * width, "F" * width), "endcodespacerange"]
    if ranges:
        lines.append("%d beginbfrange" % len(ranges))
        lines.extend("<%0*X> <%0*X> <%04X>" % (width, r[0], width, r[1], r[2]) for r in ranges)
        lines.append("endbfrange")
    if entries:
        lines.append("%d beginbfchar" % len(entries))
        lines.extend("<%0*X> <%04X>" % (width, e[0], e[1]) for e in entries)
        lines.append("endbfchar")
    lines += ["endcmap", "CMapName currentdict /CMap defineresource pop", "end", "end"]
    return "\n".join(lines)


def build():
    pdf = PDFBuilder(version="1.4")
    f1 = pdf.add("<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>")
    f2 = pdf.add("<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>")
    f3 = pdf.add("<< /Type /Font /Subtype /Type1 /BaseFont /Times-Roman /Encoding "
                 "<< /Type /Encoding /BaseEncoding /WinAnsiEncoding /Differences [1 /fi /fl] >> >>")
    # Courier-Bold: codes 1 and 2 draw a bullet and a cross but /ToUnicode says tick and cross
    tu4 = pdf.add_stream("", _to_unicode_cmap([(1, 0x2713), (2, 0x2717)], width=2).encode("ascii"), flate_data=True)
    f4 = pdf.add("<< /Type /Font /Subtype /Type1 /BaseFont /Courier-Bold /Encoding << /Type /Encoding /BaseEncoding /WinAnsiEncoding /Differences [1 /bullet /multiply] >> /ToUnicode %d 0 R >>" % tu4)
    # Type0 Identity-H, non-embedded, code = Unicode scalar for printable ASCII
    tu5 = pdf.add_stream("", _to_unicode_cmap([], [(0x20, 0x7E, 0x20)]).encode("ascii"), flate_data=True)
    descriptor = pdf.add("<< /Type /FontDescriptor /FontName /Helvetica /Flags 32 /FontBBox [-166 -225 1000 931] "
                         "/ItalicAngle 0 /Ascent 718 /Descent -207 /CapHeight 718 /StemV 88 >>")
    cid = pdf.add("<< /Type /Font /Subtype /CIDFontType2 /BaseFont /Helvetica /CIDSystemInfo "
                  "<< /Registry (Adobe) /Ordering (Identity) /Supplement 0 >> /FontDescriptor %d 0 R "
                  "/DW 556 /CIDToGIDMap /Identity >>" % descriptor)
    f5 = pdf.add("<< /Type /Font /Subtype /Type0 /BaseFont /Helvetica /Encoding /Identity-H "
                 "/DescendantFonts [%d 0 R] /ToUnicode %d 0 R >>" % (cid, tu5))

    width, height, pixels = _logo_pixels()
    logo = pdf.add_stream("/Type /XObject /Subtype /Image /Width %d /Height %d /ColorSpace /DeviceRGB "
                          "/BitsPerComponent 8" % (width, height), pixels, flate_data=True)
    jpeg = pdf.add_stream("/Type /XObject /Subtype /Image /Width 320 /Height 180 /ColorSpace /DeviceRGB "
                          "/BitsPerComponent 8 /Filter /DCTDecode",
                          base64.b64decode("".join(_CHART_JPEG_B64)))
    icons = []
    for color in ((70, 160, 90), (230, 170, 40), (200, 60, 50)):
        w, h, px = _icon_pixels(color)
        icons.append(pdf.add_stream("/Type /XObject /Subtype /Image /Width %d /Height %d /ColorSpace "
                                    "/DeviceRGB /BitsPerComponent 8" % (w, h), px, flate_data=True))

    fonts = "/Font << /F1 %d 0 R /F2 %d 0 R /F3 %d 0 R /F4 %d 0 R /F5 %d 0 R >>" % (f1, f2, f3, f4, f5)
    contents = [_front_page(), _table_page(2, 0, 28), _table_page(3, 28, 28), _notes_page()]
    pages_ref = pdf.reserve()
    kids = []
    for index, data in enumerate(contents):
        stream = pdf.add_stream("", data, flate_data=True)
        xobjects = {}
        if index == 0:
            xobjects = {"Im1": logo, "Im2": jpeg}
        elif index in (1, 2):
            xobjects = {"Ip1": icons[0], "Ip2": icons[1], "Ip3": icons[2]}
        xo = ""
        if xobjects:
            xo = "/XObject << " + " ".join("/%s %d 0 R" % kv for kv in sorted(xobjects.items())) + " >>"
        page = pdf.add("<< /Type /Page /Parent %d 0 R /MediaBox [0 0 %d %d] /Resources << %s %s >> "
                       "/Contents %d 0 R >>" % (pages_ref, PAGE_W, PAGE_H, fonts, xo, stream))
        kids.append(page)
    pdf.set(pages_ref, "<< /Type /Pages /Kids [%s] /Count %d >>"
            % (" ".join("%d 0 R" % k for k in kids), len(kids)))
    info = pdf.add("<< /Title (Weekly Service Desk Summary, week 7) /Author (Branch Systems Team) "
                   "/Subject (Fictional sample document) /Producer (pdfreader example generator) >>")
    catalog = pdf.add("<< /Type /Catalog /Pages %d 0 R >>" % pages_ref)
    return pdf.build(root=catalog, info=info)
