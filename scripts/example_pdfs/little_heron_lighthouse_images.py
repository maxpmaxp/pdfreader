"""Visitor leaflet of the invented "Little Heron Lighthouse" with five pictures.

Story: a one-page leaflet for a fictional lighthouse museum, carrying a palette
logo, an RGB badge, a grey tide chart, a stencil icon and a JPEG photo.

Corner cases covered (every image is an XObject on the single page):

* ``img0`` 148x200, 8 bit, ``[/Indexed /DeviceRGB 7 <stream>]``, with
  ``/Filter [/FlateDecode]`` (an array): the palette image whose lookup table
  is a separate (indirect) stream and whose filter is a one-element array,
  as in the document this example replaces. Converts to mode ``P``.
* ``img5`` 16x16 Indexed image whose lookup table is a *hex string* instead
  of a stream (issue #98, "Not enough image data": ``to_Pillow()`` failed on
  ``HexString`` lookups).
* ``img1`` 96x64 ``/DeviceRGB`` 8 bit Flate: plain truecolour (mode ``RGB``).
* ``img2`` 64x64 ``/DeviceGray`` 8 bit Flate: documents the known limitation
  that only the spelling ``DeviceGrey`` is mapped to mode ``L`` (see
  doc/images.rst); ``DeviceGray`` falls back to mode ``P``.
* ``img3`` 64x64 ``/ImageMask true`` 1 bit, no filter: a stencil (the
  ``ImageMask`` branch of ``to_Pillow()``, mode ``1``).
* ``img4`` 48x48 ``/DeviceRGB`` JPEG (``/DCTDecode``): the DCT branch
  (issue #101, "DCT Decoding Error"); the bytes are embedded as base64 so
  the generator needs no imaging library.
* Two Type1 fonts with ``/ToUnicode`` CMaps for the text.

Consumers: doc/examples/extract_image.rst (doctests and the two screenshots
doc/examples/img/example-logo.png and example-image-mask.png),
pdfreader/test_cli.py (image summary in the JSON report) and
pdfreader/viewer/test_streaming.py (streaming vs. full rendering).

All content, names and numbers are fictional.
"""
import base64

from .writer import PDFBuilder, flate

OUTPUT = "doc/examples/pdfs/little-heron-lighthouse-images.pdf"

JPEG_B64 = (
    "/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAUDBAQEAwUEBAQFBQUGBwwIBwcHBw8LCwkMEQ8S"
    "EhEPERETFhwXExQaFRERGCEYGh0dHx8fExciJCIeJBweHx7/2wBDAQUFBQcGBw4ICA4eFBEU"
    "Hh4eHh4eHh4eHh4eHh4eHh4eHh4eHh4eHh4eHh4eHh4eHh4eHh4eHh4eHh4eHh4eHh7/wAAR"
    "CAAwADADAREAAhEBAxEB/8QAHwAAAQUBAQEBAQEAAAAAAAAAAAECAwQFBgcICQoL/8QAtRAA"
    "AgEDAwIEAwUFBAQAAAF9AQIDAAQRBRIhMUEGE1FhByJxFDKBkaEII0KxwRVS0fAkM2JyggkK"
    "FhcYGRolJicoKSo0NTY3ODk6Q0RFRkdISUpTVFVWV1hZWmNkZWZnaGlqc3R1dnd4eXqDhIWG"
    "h4iJipKTlJWWl5iZmqKjpKWmp6ipqrKztLW2t7i5usLDxMXGx8jJytLT1NXW19jZ2uHi4+Tl"
    "5ufo6erx8vP09fb3+Pn6/8QAHwEAAwEBAQEBAQEBAQAAAAAAAAECAwQFBgcICQoL/8QAtREA"
    "AgECBAQDBAcFBAQAAQJ3AAECAxEEBSExBhJBUQdhcRMiMoEIFEKRobHBCSMzUvAVYnLRChYk"
    "NOEl8RcYGRomJygpKjU2Nzg5OkNERUZHSElKU1RVVldYWVpjZGVmZ2hpanN0dXZ3eHl6goOE"
    "hYaHiImKkpOUlZaXmJmaoqOkpaanqKmqsrO0tba3uLm6wsPExcbHyMnK0tPU1dbX2Nna4uPk"
    "5ebn6Onq8vP09fb3+Pn6/9oADAMBAAIRAxEAPwDiYovav1evI+PoTLUUXtXj15HtUJlqKKvH"
    "ryPZoTLUUVeNXke1QmWoovavHryPaoTLcUXtXj15HtUJnORRe1fuFeR/OdCZaii9q8evI9mh"
    "M09N0q/vt/2KxubrZjf5MTPtz0zgcdD+VfPY/H4fDW9tUUb7XaV/vPdwqnP4U2XLjR9SsohL"
    "eafd20ZbaGlhZAT6ZI68GvG/tDDYiTjRqRk/Jp/ke1SUo/ErCRRe1cFeR6+HmW4ovavHryPa"
    "w8znIovav3CvI/nKhM09GsPt2p2llv8AL+0TJFv2527mAzjv1r53NMX9Vw1Sva/JFu3eyvY9"
    "/Ar2tWNO9rtL7z6A0jTbTSrCOysoljjRQCQoBcgAbmwBljgZNfzhj8fXx9eVevK7d+9lreyv"
    "eyV9EfplGjCjBQgtF/X3k9zBBcwtBcwxzRNjckihlODnkGuanVnSkp02011WjNWk9GePa/pU"
    "el63c2MUjSRxkbWYc4KgjP0ziv0vCY2WLwsa0lZv9HYxpvklYhii9q5a8j16EznIovav3CvI"
    "/nOhM1NDdLPVrO7kVikE6SMFHJCsCce/FfN5vSlicJVox3lGSV9tU0fQZdXVKtCpLZNP7me7"
    "W00dxbx3ELbopUDo2MZBGQea/nOtRnRqSpTVpRbT9Voz9Zp1I1IKcdnqSVmWeWeI54dQ165u"
    "7fcYnKhSRjOFAz+lfoeBozw2EhSqbq/4ts89VVOo2tivFF7Vz15Hq0JnORRe1fuFeR/OVCZa"
    "ii9q8evI9rDzNnR9U1PTI3jsrpokc7mXaGGfXBBx/wDqr5bNMrweOkp14Xa63a/Jr+vU+kwG"
    "YV8PHlpysn/XUu3er6rqFv8AZ7u7aSIkEqEVc49cAZrxYZVg8JP2lGFn6t/m2e0swr1o8s5X"
    "XyK8UXtWNeR6FCZbii9q8evI9mhM5yKH2r9wrzP5zoTLUUPtXj15ntUJlqKH2rxq8z2aEy1F"
    "D7V49eZ7VCZaih9q8evI9qhMtxQ+1ePXke1Qmf/Z"
)

PALETTE = [
    (135, 190, 235),  # 0 sky
    (20, 85, 150),    # 1 sea
    (250, 250, 245),  # 2 tower white
    (200, 40, 40),    # 3 red band
    (90, 85, 80),     # 4 rock
    (255, 215, 60),   # 5 lamp
    (30, 30, 40),     # 6 outline / dark
    (120, 170, 80),   # 7 spare (grass)
]
W0, H0 = 148, 200


def logo_pixels():
    """Lighthouse on a rock, palette indexes, row-major."""
    rows = []
    for y in range(H0):
        row = bytearray()
        for x in range(W0):
            c = 0
            if y >= 150:
                c = 1
            half = 16 + (y - 40) * 22 // 110 if 40 <= y <= 150 else 0
            if 40 <= y <= 150 and abs(x - 74) <= half:
                c = 3 if (y // 22) % 2 == 1 else 2
                if abs(abs(x - 74) - half) < 2:
                    c = 6
            if 28 <= y < 40 and abs(x - 74) <= 24:
                c = 6
            if 10 <= y < 28 and abs(x - 74) <= 12:
                c = 5 if abs(x - 74) < 11 and y > 11 else 6
            if 2 <= y < 10 and abs(x - 74) <= (y - 2):
                c = 6
            if 140 <= y < 175 and abs(x - 74) <= 60 - (y - 140) // 2 and \
                    abs(x - 74) > 8 + (150 - y if y < 150 else 0):
                c = 4
            if y >= 175 and c == 1 and (x + y) % 17 == 0:
                c = 0
            row.append(c)
        rows.append(bytes(row))
    return b"".join(rows)


def rgb_pixels(w=96, h=64):
    out = bytearray()
    for y in range(h):
        for x in range(w):
            if y < 40:
                out += bytes((60 + y, 140 + y, 220))
            else:
                wave = (x * 5 + y * 3) % 24 < 3
                out += bytes((30, 100, 170) if not wave else (200, 225, 245))
    return bytes(out)


def gray_pixels(w=64, h=64):
    """Tide chart: dark area under a sine-like curve, light above."""
    tri = [abs((x * 4) % 64 - 32) for x in range(w)]
    out = bytearray()
    for y in range(h):
        for x in range(w):
            top = 8 + tri[x] * 3 // 2
            out.append(40 + y * 2 if y >= top else 235 - x)
    return bytes(out)


def mask_bits(w=64, h=64):
    """1 bit stencil: a five-pointed-star-like diamond ring; 0 paints."""
    rows = bytearray()
    for y in range(h):
        bits = 0
        for x in range(w):
            d = abs(x - 31.5) + abs(y - 31.5)
            paint = d < 28 and d > 14 or abs(x - 32) < 3 or abs(y - 32) < 3 and d < 28
            bits = (bits << 1) | (0 if paint else 1)
        rows += bits.to_bytes(w // 8, "big")
    return bytes(rows)


def build():
    pdf = PDFBuilder(version="1.7")
    page = pdf.reserve()
    pages = pdf.reserve()
    cmap = (b"/CIDInit /ProcSet findresource begin 12 dict begin begincmap\n"
            b"/CMapName /Adobe-Identity-UCS def /CMapType 2 def\n"
            b"1 begincodespacerange <00> <FF> endcodespacerange\n"
            b"1 beginbfrange <20> <7E> <0020> endbfrange\n"
            b"endcmap CMapName currentdict /CMap defineresource pop end end")
    tounicode = pdf.add_stream("", cmap)
    f1 = pdf.add("<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold "
                 "/Encoding /WinAnsiEncoding /ToUnicode %d 0 R >>" % tounicode)
    f2 = pdf.add("<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica "
                 "/Encoding /WinAnsiEncoding /ToUnicode %d 0 R >>" % tounicode)

    palette = b"".join(bytes(c) for c in PALETTE)
    lookup_stream = pdf.add_stream("", palette, flate_data=True)
    img0 = pdf.add_stream(
        "/Type /XObject /Subtype /Image /Width 148 /Height 200 "
        "/BitsPerComponent 8 /ColorSpace [/Indexed /DeviceRGB 7 %d 0 R]"
        % lookup_stream, logo_pixels())
    pdf._streams[img0] = (pdf._streams[img0][0] + b" /Filter [/FlateDecode]",
                          flate(logo_pixels()))
    hexlookup = "".join("%02X%02X%02X" % c for c in PALETTE)
    img5 = pdf.add_stream(
        "/Type /XObject /Subtype /Image /Width 16 /Height 16 "
        "/BitsPerComponent 8 /ColorSpace [/Indexed /DeviceRGB 7 <%s>]" % hexlookup,
        bytes((x // 2 + y // 2) % 8 for y in range(16) for x in range(16)),
        flate_data=True)
    img1 = pdf.add_stream(
        "/Type /XObject /Subtype /Image /Width 96 /Height 64 "
        "/BitsPerComponent 8 /ColorSpace /DeviceRGB", rgb_pixels(), flate_data=True)
    img2 = pdf.add_stream(
        "/Type /XObject /Subtype /Image /Width 64 /Height 64 "
        "/BitsPerComponent 8 /ColorSpace /DeviceGray", gray_pixels(), flate_data=True)
    img3 = pdf.add_stream(
        "/Type /XObject /Subtype /Image /Width 64 /Height 64 "
        "/BitsPerComponent 1 /ImageMask true", mask_bits())
    img4 = pdf.add_stream(
        "/Type /XObject /Subtype /Image /Width 48 /Height 48 "
        "/BitsPerComponent 8 /ColorSpace /DeviceRGB /Filter /DCTDecode",
        base64.b64decode(JPEG_B64))

    content = b"""q 148 0 0 200 56 560 cm /img0 Do Q
BT /F1 24 Tf 230 720 Td (Little Heron Lighthouse) Tj ET
BT /F2 12 Tf 230 696 Td (Visitor leaflet - season of invented tides) Tj ET
BT /F2 11 Tf 230 676 Td (Tower open daily 10:00 to 16:00. Questions: visit@example.org) Tj ET
BT /F2 11 Tf 230 660 Td (Information desk: 555-0142) Tj ET
BT /F1 14 Tf 56 520 Td (Harbour badge) Tj ET
q 96 0 0 64 56 446 cm /img1 Do Q
BT /F1 14 Tf 200 520 Td (Tide chart) Tj ET
q 64 0 0 64 200 446 cm /img2 Do Q
BT /F1 14 Tf 320 520 Td (Stencil icon) Tj ET
q 0.8 0.1 0.1 rg 64 0 0 64 320 446 cm /img3 Do Q
BT /F1 14 Tf 440 520 Td (Keeper's photo) Tj ET
q 96 0 0 96 440 414 cm /img4 Do Q
q 32 0 0 32 56 400 cm /img5 Do Q
"""
    contents = pdf.add_stream("", content, flate_data=True)
    pdf.set(page, "<< /Type /Page /Parent %d 0 R /MediaBox [0 0 612 792] "
                  "/Resources << /Font << /F1 %d 0 R /F2 %d 0 R >> "
                  "/XObject << /img0 %d 0 R /img1 %d 0 R /img2 %d 0 R "
                  "/img3 %d 0 R /img4 %d 0 R /img5 %d 0 R >> >> /Contents %d 0 R >>"
            % (pages, f1, f2, img0, img1, img2, img3, img4, img5, contents))
    pdf.set(pages, "<< /Type /Pages /Kids [%d 0 R] /Count 1 >>" % page)
    info = pdf.add("<< /Title (Little Heron Lighthouse visitor leaflet) "
                   "/Producer (pdfreader example generator) >>")
    catalog = pdf.add("<< /Type /Catalog /Pages %d 0 R >>" % pages)
    return pdf.build(root=catalog, info=info)
