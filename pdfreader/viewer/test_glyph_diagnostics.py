from collections import OrderedDict
from io import BytesIO
import unittest

from pdfreader import CacheLimits

from .simple import SimplePDFViewer


def _object(number, body):
    return (
        str(number).encode("ascii")
        + b" 0 obj\n"
        + body
        + b"\nendobj\n"
    )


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


def _pdf(objects):
    data = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = {}
    for number, body in objects.items():
        offsets[number] = len(data)
        data.extend(_object(number, body))
    xref_offset = len(data)
    size = max(objects) + 1
    data.extend(b"xref\n0 " + str(size).encode("ascii") + b"\n")
    data.extend(b"0000000000 65535 f \n")
    for number in range(1, size):
        offset = offsets.get(number)
        if offset is None:
            data.extend(b"0000000000 00000 f \n")
        else:
            data.extend(
                "{:010d} 00000 n \n".format(offset).encode("ascii")
            )
    data.extend(
        b"trailer\n<< /Size "
        + str(size).encode("ascii")
        + b" /Root 1 0 R >>\nstartxref\n"
        + str(xref_offset).encode("ascii")
        + b"\n%%EOF\n"
    )
    return bytes(data)


def glyph_diagnostic_pdf():
    cmap = b"""/CIDInit /ProcSet findresource begin
12 dict begin
begincmap
/CMapName /Incomplete def
1 begincodespacerange
<00> <FF>
endcodespacerange
1 beginbfchar
<01> <0041>
endbfchar
endcmap
end end
"""
    page_content = (
        b"BT /F1 12 Tf <02> Tj /F2 12 Tf <02> Tj ET q /Fm Do Q"
    )
    form_content = b"BT /F1 12 Tf <02> Tj ET"
    objects = OrderedDict()
    objects[1] = b"<< /Type /Catalog /Pages 2 0 R >>"
    objects[2] = b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>"
    objects[3] = (
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 100 100] "
        b"/Resources << /Font << /F1 5 0 R /F2 6 0 R >> "
        b"/XObject << /Fm 9 0 R >> >> /Contents 4 0 R >>"
    )
    objects[4] = _stream(page_content)
    objects[5] = (
        b"<< /Type /Font /Subtype /Type0 /BaseFont /FontOne "
        b"/Encoding /Identity-H /ToUnicode 7 0 R >>"
    )
    objects[6] = (
        b"<< /Type /Font /Subtype /Type0 /BaseFont /FontTwo "
        b"/Encoding /Identity-H /ToUnicode 8 0 R >>"
    )
    objects[7] = _stream(cmap)
    objects[8] = _stream(cmap)
    objects[9] = _stream(
        form_content,
        prefix=(
            b"/Type /XObject /Subtype /Form /BBox [0 0 10 10] "
            b"/Resources << /Font << /F1 5 0 R >> >>"
        ),
    )
    return _pdf(objects)


class ViewerGlyphDiagnosticsTests(unittest.TestCase):

    def viewer(self, collect=False):
        return SimplePDFViewer(
            BytesIO(glyph_diagnostic_pdf()),
            collect_glyph_diagnostics=collect,
        )

    def test_collection_is_opt_in_and_legacy_output_is_exact(self):
        legacy = self.viewer()
        legacy.render()
        observed = self.viewer(collect=True)
        observed.render()

        self.assertEqual(observed.canvas.strings, legacy.canvas.strings)
        self.assertEqual(observed.canvas.text_content, legacy.canvas.text_content)
        self.assertEqual(len(legacy.glyph_diagnostics), 0)

    def test_distinguishes_fonts_and_counts_nested_form_occurrences(self):
        viewer = self.viewer(collect=True)

        viewer.render()

        diagnostics = list(viewer.glyph_diagnostics)
        self.assertEqual(len(diagnostics), 2)
        by_font = {item.font_name: item for item in diagnostics}
        self.assertEqual(by_font["FontOne"].font_key, "object:5:0")
        self.assertEqual(by_font["FontOne"].code_hex, "02")
        self.assertEqual(by_font["FontOne"].count, 2)
        self.assertEqual(by_font["FontOne"].resource_names, ("F1",))
        self.assertEqual(by_font["FontOne"].page_numbers, (1,))
        self.assertEqual(by_font["FontTwo"].font_key, "object:6:0")
        self.assertEqual(by_font["FontTwo"].count, 1)

    def test_diagnostics_are_document_local(self):
        first = self.viewer(collect=True)
        second = self.viewer(collect=True)

        first.render()

        self.assertEqual(len(first.glyph_diagnostics), 2)
        self.assertEqual(len(second.glyph_diagnostics), 0)

    def test_bounded_caches_preserve_glyph_diagnostics(self):
        viewer = SimplePDFViewer(
            BytesIO(glyph_diagnostic_pdf()),
            collect_glyph_diagnostics=True,
            cache_limits=CacheLimits(
                resolved_objects=4,
                registry_objects=8,
                decoders=1,
                cmaps=1,
                pages=1,
                canvases=1,
            ),
        )

        viewer.render()

        diagnostics = list(viewer.glyph_diagnostics)
        self.assertEqual(2, len(diagnostics))
        self.assertEqual(3, sum(item.count for item in diagnostics))
        self.assertEqual(
            1, viewer.cache_statistics["decoder"]["decoders"]["max_size"]
        )
        self.assertEqual(
            1, viewer.cache_statistics["decoder"]["cmaps"]["max_size"]
        )
        self.assertGreater(
            viewer.cache_statistics["decoder"]["decoders"]["evictions"], 0
        )
        self.assertGreater(
            viewer.cache_statistics["decoder"]["cmaps"]["evictions"], 0
        )


if __name__ == "__main__":
    unittest.main()
