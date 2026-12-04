from collections import OrderedDict
from io import BytesIO
import unittest

from pdfreader import CacheLimits, ExtractionException, UnknownGlyphError

from .simple import SimplePDFViewer
from ..types.content import Operator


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


def actual_text_pdf():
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
        b"BT /F1 12 Tf /Span << /ActualText <FEFF03A9> >> "
        b"BDC /Point << /Contents <01> >> DP <02> Tj EMC ET"
    )
    objects = OrderedDict()
    objects[1] = b"<< /Type /Catalog /Pages 2 0 R >>"
    objects[2] = b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>"
    objects[3] = (
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 100 100] "
        b"/Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>"
    )
    objects[4] = _stream(page_content)
    objects[5] = (
        b"<< /Type /Font /Subtype /Type0 /BaseFont /FontOne "
        b"/Encoding /Identity-H /ToUnicode 6 0 R >>"
    )
    objects[6] = _stream(cmap)
    return _pdf(objects)


class ViewerGlyphDiagnosticsTests(unittest.TestCase):

    def viewer(self, collect=False, **kwargs):
        return SimplePDFViewer(
            BytesIO(glyph_diagnostic_pdf()),
            collect_glyph_diagnostics=collect,
            **kwargs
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

    def test_resolver_can_map_same_code_differently_per_font(self):
        calls = []

        def resolve(info):
            calls.append(info)
            return {"FontOne": "\u03b1", "FontTwo": "\u03b2"}[info.font_name]

        viewer = self.viewer(glyph_resolver=resolve)

        viewer.render()

        self.assertEqual(viewer.canvas.strings, ["\u03b1", "\u03b2"])
        self.assertEqual(viewer.canvas.forms["Fm"].strings, ["\u03b1"])
        self.assertEqual([info.code_hex for info in calls], ["02", "02", "02"])
        self.assertEqual(
            [info.font_name for info in calls],
            ["FontOne", "FontTwo", "FontOne"],
        )

    def test_resolver_and_mapping_are_document_local(self):
        first = self.viewer(glyph_resolver=lambda info: "first")
        second = self.viewer(glyph_resolver=lambda info: "second")

        first.render()
        second.render()

        self.assertEqual(first.canvas.strings, ["first", "first"])
        self.assertEqual(second.canvas.strings, ["second", "second"])

    def test_resolver_errors_keep_application_exception_types(self):
        viewer = self.viewer(glyph_resolver=lambda info: 42)

        with self.assertRaises(TypeError):
            viewer.render()

    def test_diagnose_policy_preserves_legacy_output(self):
        legacy = self.viewer()
        diagnosed = self.viewer(unknown_glyph_policy="diagnose")

        legacy.render()
        diagnosed.render()

        self.assertEqual(diagnosed.canvas.strings, legacy.canvas.strings)
        self.assertEqual(len(diagnosed.glyph_diagnostics), 2)

    def test_replace_and_escape_policies_are_opt_in(self):
        replaced = self.viewer(
            unknown_glyph_policy="replace",
            unknown_glyph_replacement="?",
        )
        escaped = self.viewer(unknown_glyph_policy="escape")

        replaced.render()
        escaped.render()

        self.assertEqual(replaced.canvas.strings, ["?", "?"])
        self.assertEqual(escaped.canvas.strings, ["\\x02", "\\x02"])
        self.assertEqual(replaced.canvas.forms["Fm"].strings, ["?"])
        self.assertEqual(escaped.canvas.forms["Fm"].strings, ["\\x02"])

    def test_raise_policy_reports_page_and_resource(self):
        viewer = self.viewer(unknown_glyph_policy="raise")

        with self.assertRaises(UnknownGlyphError) as raised:
            viewer.render()

        self.assertEqual(raised.exception.glyph.font_name, "FontOne")
        self.assertEqual(raised.exception.glyph.resource_name, "F1")
        self.assertEqual(raised.exception.glyph.page_number, 1)

    def test_resolver_survives_bounded_decoder_cache_eviction(self):
        viewer = SimplePDFViewer(
            BytesIO(glyph_diagnostic_pdf()),
            glyph_resolver=lambda info: info.font_name[-3:],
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

        self.assertEqual(viewer.canvas.strings, ["One", "Two"])
        self.assertEqual(viewer.canvas.forms["Fm"].strings, ["One"])
        self.assertGreater(
            viewer.cache_statistics["decoder"]["decoders"]["evictions"], 0
        )

    def test_actual_text_precedes_custom_resolver_and_policy(self):
        calls = []
        viewer = SimplePDFViewer(
            BytesIO(actual_text_pdf()),
            glyph_resolver=lambda info: calls.append(info) or "wrong",
            unknown_glyph_policy="replace",
        )

        viewer.render()

        self.assertEqual(viewer.canvas.strings, ["\u03a9"])
        self.assertEqual(calls, [])

    def test_actual_text_support_is_opt_in_for_legacy_compatibility(self):
        legacy = SimplePDFViewer(BytesIO(actual_text_pdf()))
        observed = SimplePDFViewer(
            BytesIO(actual_text_pdf()),
            collect_glyph_diagnostics=True,
        )

        legacy.render()
        observed.render()

        self.assertEqual(observed.canvas.strings, legacy.canvas.strings)
        self.assertEqual(len(observed.glyph_diagnostics), 1)

    def test_malformed_actual_text_reports_current_page(self):
        viewer = SimplePDFViewer(
            BytesIO(actual_text_pdf()),
            collect_glyph_diagnostics=True,
            unknown_glyph_policy="diagnose",
        )
        viewer.current_page_number = 4
        viewer._diagnostic_page_number = None

        with self.assertRaises(ExtractionException) as raised:
            viewer.on_BDC(Operator("BDC", ["Span", {"ActualText": b"\xfe\xff\x00"}]))

        self.assertEqual(raised.exception.page, 4)
        self.assertEqual(raised.exception.operator, "BDC")


def simple_font_pdf(font_body):
    objects = OrderedDict()
    objects[1] = b"<< /Type /Catalog /Pages 2 0 R >>"
    objects[2] = b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>"
    objects[3] = (
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 100 100] "
        b"/Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>"
    )
    objects[4] = _stream(b"BT /F1 12 Tf (Hello) Tj ET")
    objects[5] = font_body
    objects[6] = _stream(b"%!PS-AdobeFont-1.0", prefix=b"/Length1 18")
    return _pdf(objects)


class SpecDefaultEncodingFontTests(unittest.TestCase):
    """Fonts with a spec-defined default encoding are not unknown glyphs."""

    STANDARD_14 = (
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"
    )
    NONSYMBOLIC_TRUETYPE = (
        b"<< /Type /Font /Subtype /TrueType /BaseFont /ArialMT "
        b"/FontDescriptor << /Type /FontDescriptor /FontName /ArialMT "
        b"/Flags 32 >> >>"
    )
    EMBEDDED_BUILTIN = (
        b"<< /Type /Font /Subtype /Type1 /BaseFont /ABCDEF+Custom "
        b"/FontDescriptor << /Type /FontDescriptor /FontName /ABCDEF+Custom "
        b"/Flags 4 /FontFile 6 0 R >> >>"
    )

    def render(self, font_body, **kwargs):
        viewer = SimplePDFViewer(
            BytesIO(simple_font_pdf(font_body)), **kwargs
        )
        viewer.render()
        return viewer

    def test_standard_font_is_not_reported_or_replaced(self):
        for policy in ("diagnose", "replace", "escape", "raise"):
            viewer = self.render(
                self.STANDARD_14, unknown_glyph_policy=policy
            )
            self.assertEqual("Hello", "".join(viewer.canvas.strings), policy)
            self.assertEqual(0, len(viewer.glyph_diagnostics), policy)

    def test_nonsymbolic_truetype_is_not_reported_or_replaced(self):
        viewer = self.render(
            self.NONSYMBOLIC_TRUETYPE, unknown_glyph_policy="replace"
        )
        self.assertEqual("Hello", "".join(viewer.canvas.strings))
        self.assertEqual(0, len(viewer.glyph_diagnostics))

    def test_embedded_symbolic_font_is_still_reported(self):
        viewer = self.render(
            self.EMBEDDED_BUILTIN, collect_glyph_diagnostics=True
        )
        self.assertGreater(len(viewer.glyph_diagnostics), 0)


if __name__ == "__main__":
    unittest.main()
