"""Regression tests for text that was dropped, fused or decoded wrongly."""
import gc
import unittest
from collections import OrderedDict
from io import BytesIO
from unittest.mock import patch

from pdfreader import ExtractionException, ResourceException
from pdfreader.codecs import codec as codec_module

from . import simple
from .graphicsstate import GraphicsStateStack
from .simple import SimplePDFViewer
from .test_glyph_diagnostics import _pdf, _stream
from ..parsers.cmap import CMapParserException
from ..types.content import Operator

HELVETICA = b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"
WINANSI = (
    b"<< /Type /Font /Subtype /TrueType /BaseFont /Arial "
    b"/Encoding /WinAnsiEncoding >>"
)


def cmap_stream(body, codespace=b"<0000> <FFFF>"):
    return _stream(
        b"/CIDInit /ProcSet findresource begin 12 dict begin begincmap\n"
        b"/CMapName /T def\n1 begincodespacerange " + codespace
        + b" endcodespacerange\n" + body + b"\nendcmap end end"
    )


def type0_font(to_unicode_object=20):
    return (
        b"<< /Type /Font /Subtype /Type0 /BaseFont /X /Encoding /Identity-H "
        b"/DescendantFonts [<< /Type /Font /Subtype /CIDFontType2 /BaseFont /X "
        b"/CIDSystemInfo << /Registry (Adobe) /Ordering (Identity) /Supplement 0 >> >>] "
        b"/ToUnicode " + str(to_unicode_object).encode("ascii") + b" 0 R >>"
    )


def build_pdf(page_content, fonts=None, extra=None, page_resources=b""):
    """A one page PDF: fonts are /F1.. (object 5..), extra objects by number."""
    objects = OrderedDict()
    objects[1] = b"<< /Type /Catalog /Pages 2 0 R >>"
    objects[2] = b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>"
    fonts = fonts or [HELVETICA]
    font_entries = b" ".join(
        "/F{} {} 0 R".format(i + 1, 5 + i).encode("ascii") for i in range(len(fonts))
    )
    objects[3] = (
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 100 100] /Resources << /Font << "
        + font_entries + b" >> " + page_resources + b" >> /Contents 4 0 R >>"
    )
    objects[4] = _stream(page_content)
    for i, font in enumerate(fonts):
        objects[5 + i] = font
    for number, body in (extra or {}).items():
        objects[number] = body
    return _pdf(objects)


def render(pdf, **kwargs):
    viewer = SimplePDFViewer(BytesIO(pdf), **kwargs)
    viewer.render()
    return viewer


def form(content, resources=b""):
    return _stream(
        content,
        prefix=b"/Type /XObject /Subtype /Form /BBox [0 0 100 100] " + resources,
    )


def form_refs(**names):
    return b"/Resources << /XObject << " + b" ".join(
        "/{} {} 0 R".format(name, number).encode("ascii") for name, number in names.items()
    ) + b" >> /Font << /F1 5 0 R >> >>"


class NestedFormTests(unittest.TestCase):

    def page_with(self, forms, page_forms):
        """``forms`` maps object number to (content, referenced names)."""
        extra = {}
        for number, (content, refs) in forms.items():
            extra[number] = form(content, form_refs(**refs))
        resources = b"/XObject << " + b" ".join(
            "/{} {} 0 R".format(name, number).encode("ascii")
            for name, number in page_forms.items()
        ) + b" >>"
        return extra, resources

    def test_text_in_a_form_drawn_from_another_form_is_extracted(self):
        extra, resources = self.page_with(
            {
                10: (b"BT /F1 12 Tf (outer) Tj ET /In Do", {"In": 11}),
                11: (b"BT /F1 12 Tf (inner) Tj ET", {}),
            },
            {"Out": 10},
        )
        viewer = render(build_pdf(
            b"BT /F1 12 Tf (page) Tj ET /Out Do", extra=extra, page_resources=resources))

        self.assertEqual(viewer.canvas.strings, ["page"])
        outer = viewer.canvas.forms["Out"]
        self.assertEqual(outer.strings, ["outer"])
        self.assertEqual(outer.forms["In"].strings, ["inner"])

    def test_nested_form_uses_its_own_resources_then_the_enclosing_ones(self):
        # the inner form has no /Resources: its font and its own children come
        # from the form that draws it
        extra = {
            10: form(b"/In Do", form_refs(In=11)),
            11: form(b"BT /F1 12 Tf (inner) Tj ET /Deep Do"),
            12: form(b"BT /F1 12 Tf (deep) Tj ET", form_refs()),
        }
        extra[10] = form(
            b"/In Do",
            b"/Resources << /XObject << /In 11 0 R /Deep 12 0 R >> /Font << /F1 5 0 R >> >>")
        viewer = render(build_pdf(
            b"/Out Do", extra=extra, page_resources=b"/XObject << /Out 10 0 R >>"))

        inner = viewer.canvas.forms["Out"].forms["In"]
        self.assertEqual(inner.strings, ["inner"])
        self.assertEqual(inner.forms["Deep"].strings, ["deep"])

    def test_form_drawing_itself_terminates(self):
        extra = {10: form(b"BT /F1 12 Tf (loop) Tj ET /Self Do", form_refs(Self=10))}
        viewer = render(build_pdf(
            b"/Out Do", extra=extra, page_resources=b"/XObject << /Out 10 0 R >>"))

        outer = viewer.canvas.forms["Out"]
        self.assertEqual(outer.strings, ["loop"])
        self.assertEqual(outer.forms, {})

    def test_forms_drawing_each_other_terminate(self):
        extra = {
            10: form(b"BT /F1 12 Tf (a) Tj ET /B Do", form_refs(B=11)),
            11: form(b"BT /F1 12 Tf (b) Tj ET /A Do", form_refs(A=10)),
        }
        viewer = render(build_pdf(
            b"/A Do", extra=extra, page_resources=b"/XObject << /A 10 0 R >>"))

        first = viewer.canvas.forms["A"]
        self.assertEqual(first.strings, ["a"])
        self.assertEqual(first.forms["B"].strings, ["b"])
        self.assertEqual(first.forms["B"].forms, {})

    def test_the_same_form_may_appear_on_separate_branches(self):
        extra = {
            10: form(b"/L Do /R Do", form_refs(L=11, R=12)),
            11: form(b"/Leaf Do", form_refs(Leaf=13)),
            12: form(b"/Leaf Do", form_refs(Leaf=13)),
            13: form(b"BT /F1 12 Tf (leaf) Tj ET", form_refs()),
        }
        viewer = render(build_pdf(
            b"/Out Do", extra=extra, page_resources=b"/XObject << /Out 10 0 R >>"))

        out = viewer.canvas.forms["Out"]
        self.assertEqual(out.forms["L"].forms["Leaf"].strings, ["leaf"])
        self.assertEqual(out.forms["R"].forms["Leaf"].strings, ["leaf"])

    def chain(self, length):
        extra = {}
        for index in range(length):
            number = 10 + index
            if index + 1 < length:
                extra[number] = form(b"/Next Do", form_refs(Next=number + 1))
            else:
                extra[number] = form(b"BT /F1 12 Tf (bottom) Tj ET", form_refs())
        return build_pdf(
            b"/Out Do", extra=extra, page_resources=b"/XObject << /Out 10 0 R >>")

    def test_deep_chain_of_forms_within_the_limit_is_rendered(self):
        viewer = render(self.chain(simple.MAX_FORM_DEPTH))
        canvas = viewer.canvas.forms["Out"]
        while canvas.forms:
            canvas = canvas.forms["Next"]
        self.assertEqual(canvas.strings, ["bottom"])

    def test_too_deep_chain_of_forms_raises_extraction_exception(self):
        with self.assertRaises(ExtractionException) as caught:
            render(self.chain(simple.MAX_FORM_DEPTH + 2))
        self.assertEqual(caught.exception.operator, "Do")

    def test_forms_multiplied_by_names_are_bounded(self):
        # one form drawn under many names, each of which draws it again
        extra = {
            10: form(b"/a Do /b Do /c Do", form_refs(a=11, b=11, c=11)),
            11: form(b"BT /F1 12 Tf (x) Tj ET", form_refs()),
        }
        pdf = build_pdf(
            b"/Out Do", extra=extra, page_resources=b"/XObject << /Out 10 0 R >>")
        with patch.object(simple, "MAX_NESTED_FORMS", 2):
            with self.assertRaises(ExtractionException):
                render(pdf)

    def test_rendering_page_again_restarts_the_form_count(self):
        extra = {
            10: form(b"/a Do /b Do", form_refs(a=11, b=11)),
            11: form(b"BT /F1 12 Tf (x) Tj ET", form_refs()),
        }
        pdf = build_pdf(
            b"/Out Do", extra=extra, page_resources=b"/XObject << /Out 10 0 R >>")
        with patch.object(simple, "MAX_NESTED_FORMS", 2):
            viewer = render(pdf, cache_limits=None)
            viewer._canvas_cache.clear()
            viewer.render()
        self.assertEqual(sorted(viewer.canvas.forms["Out"].forms), ["a", "b"])

    def test_nested_forms_obey_the_extraction_intent(self):
        extra = {
            10: form(b"/In Do", form_refs(In=11)),
            11: form(b"BT /F1 12 Tf (inner) Tj ET", form_refs()),
        }
        pdf = build_pdf(
            b"/Out Do", extra=extra, page_resources=b"/XObject << /Out 10 0 R >>")
        summary = list(SimplePDFViewer(BytesIO(pdf)).stream_pages(categories=["forms"]))
        self.assertEqual(
            summary[0]["forms"][0]["forms"][0]["strings"], ["inner"])


class StrayRestoreTests(unittest.TestCase):

    def test_stray_Q_keeps_the_font_of_a_simple_font(self):
        # code 0x93 is a left double quote in WinAnsi and a control code in Latin-1
        viewer = render(build_pdf(
            b"BT /F1 12 Tf (\x93a) Tj Q (\x93b) Tj ET", fonts=[WINANSI]))
        self.assertEqual(viewer.canvas.strings, ["\u201ca", "\u201cb"])

    def test_stray_Q_keeps_the_font_of_a_type0_font(self):
        to_unicode = cmap_stream(b"2 beginbfchar\n<0001> <0041>\n<0002> <0042>\nendbfchar")
        viewer = render(build_pdf(
            b"BT /F1 12 Tf <0001> Tj Q <0002> Tj ET",
            fonts=[type0_font()], extra={20: to_unicode}))
        self.assertEqual(viewer.canvas.strings, ["A", "B"])

    def test_matching_q_and_Q_still_restore_the_font(self):
        viewer = render(build_pdf(
            b"BT /F1 12 Tf (\x93) Tj ET q BT /F2 12 Tf (\x93) Tj ET Q BT (\x93) Tj ET",
            fonts=[WINANSI, HELVETICA]))
        first, inside, after = viewer.canvas.strings
        self.assertEqual((first, after), ("\u201c", "\u201c"))
        self.assertNotEqual(inside, "\u201c")

    def test_restore_ignores_the_base_state(self):
        stack = GraphicsStateStack()
        stack.state.Font = ["F1", 12]
        stack.restore_state()
        stack.restore_state()
        self.assertEqual(stack.state.font_name, "F1")
        stack.save_state()
        stack.state.Font = ["F2", 12]
        stack.restore_state()
        self.assertEqual(stack.state.font_name, "F1")

    def test_saved_state_does_not_copy_large_values(self):
        stack = GraphicsStateStack()
        dash = list(range(1000))
        stack.state.D = dash
        stack.save_state()
        self.assertIs(stack.state.D, dash)
        stack.state.D = [1]
        stack.restore_state()
        self.assertIs(stack.state.D, dash)

    def test_flatness_is_stored_in_the_flatness_field(self):
        viewer = render(build_pdf(b"7 i"))
        self.assertEqual(viewer.gss.state.I, 7)


class DifferencesFontTests(unittest.TestCase):

    DIFFERENCES = (
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding "
        b"<< /Type /Encoding /BaseEncoding /WinAnsiEncoding /Differences %s >> >>"
    )

    def font(self, differences):
        return self.DIFFERENCES % differences

    def test_repeated_strings_do_not_grow_the_glyph_name_cache(self):
        pdf = build_pdf(
            b"BT /F1 12 Tf " + b"(ABC) Tj " * 300 + b"ET",
            fonts=[self.font(b"[65 /W /Y /Z]")])
        viewer = SimplePDFViewer(BytesIO(pdf))
        gc.collect()
        before = len(codec_module._cache)
        viewer.render()
        gc.collect()
        self.assertEqual(viewer.canvas.strings, ["WYZ"] * 300)
        self.assertLessEqual(len(codec_module._cache) - before, 1)

    def test_codec_is_built_once_per_decoder(self):
        from ..codecs import decoder
        with patch.object(decoder, "DifferencesCodec", wraps=decoder.DifferencesCodec) as build:
            viewer = render(build_pdf(
                b"BT /F1 12 Tf (A) Tj (B) Tj (C) Tj ET",
                fonts=[self.font(b"[65 /W /Y /Z]")]))
        self.assertEqual(viewer.canvas.strings, ["W", "Y", "Z"])
        self.assertEqual(build.call_count, 1)

    def test_codec_classes_are_not_kept_alive_by_the_cache(self):
        from ..codecs.differences import DifferencesCodec
        from unittest.mock import Mock
        gc.collect()
        before = len(codec_module._cache)
        for _ in range(50):
            encoding = Mock()
            encoding.BaseEncoding = "WinAnsiEncoding"
            encoding.Differences = [65, "W"]
            DifferencesCodec(encoding).decode(b"A")
        gc.collect()
        self.assertLessEqual(len(codec_module._cache), before)

    def test_differences_not_starting_with_a_code_raise_resource_exception(self):
        pdf = build_pdf(
            b"BT /F1 12 Tf (A) Tj ET", fonts=[self.font(b"[/W 65 /Y]")])
        with self.assertRaises(ResourceException):
            render(pdf)

    def test_lone_surrogate_glyph_name_gives_replacement_character(self):
        viewer = render(build_pdf(
            b"BT /F1 12 Tf (A) Tj ET", fonts=[self.font(b"[65 /uniD83D]")]))
        self.assertEqual(viewer.canvas.strings, ["\ufffd"])
        viewer.canvas.strings[0].encode("utf-8")


class ToUnicodeTests(unittest.TestCase):

    def strings(self, cmap_body, content):
        pdf = build_pdf(
            b"BT /F1 12 Tf " + content + b" ET",
            fonts=[type0_font()], extra={20: cmap_stream(cmap_body)})
        return render(pdf).canvas.strings

    def test_surrogate_pair_destination_is_one_character(self):
        self.assertEqual(
            self.strings(b"1 beginbfchar\n<0001> <D83DDE00>\nendbfchar", b"<0001> Tj"),
            ["\U0001F600"])

    def test_multi_character_destination(self):
        self.assertEqual(
            self.strings(b"1 beginbfchar\n<0001> <00660069>\nendbfchar", b"<0001> Tj"),
            ["fi"])

    def test_range_with_surrogate_pair_destination_increments_the_last_unit(self):
        self.assertEqual(
            self.strings(
                b"1 beginbfrange\n<0010> <0012> <D835DC00>\nendbfrange",
                b"<001000110012> Tj"),
            ["\U0001D400\U0001D401\U0001D402"])

    def test_range_with_multi_character_destination(self):
        self.assertEqual(
            self.strings(
                b"1 beginbfrange\n<0001> <0002> <00660069>\nendbfrange", b"<00010002> Tj"),
            ["fifj"])

    def test_range_with_array_destinations(self):
        self.assertEqual(
            self.strings(
                b"1 beginbfrange\n<0001> <0002> [<D83DDE00> <00660069>]\nendbfrange",
                b"<00010002> Tj"),
            ["\U0001F600fi"])

    def test_array_shorter_than_its_range_maps_the_codes_it_covers(self):
        self.assertEqual(
            self.strings(
                b"1 beginbfrange\n<0001> <0003> [<0041> <0042>]\nendbfrange",
                b"<000100020003> Tj"),
            ["AB\x03"])

    def test_lone_surrogates_never_reach_the_text(self):
        strings = self.strings(
            b"2 beginbfchar\n<0001> <D83D>\n<0002> <DE00>\nendbfchar\n"
            b"1 beginbfrange\n<0010> <0011> <D83D>\nendbfrange",
            b"<0001> Tj <0002> Tj <00100011> Tj")
        self.assertEqual(strings, ["\ufffd", "\ufffd", "\ufffd\ufffd"])
        for text in strings:
            text.encode("utf-8")

    def test_range_bounds_of_different_lengths_raise_cmap_parser_exception(self):
        with self.assertRaises(CMapParserException):
            self.strings(
                b"1 beginbfrange\n<01> <0002> <0041>\nendbfrange", b"<0001> Tj")


class MalformedOperatorTests(unittest.TestCase):

    def test_text_operators_without_operands_are_ignored(self):
        viewer = render(build_pdf(
            b"BT /F1 12 Tf Tj TJ ' (ok) Tj 1 TJ /X Do BDC DP EMC ET"))
        self.assertEqual(viewer.canvas.strings, ["ok"])

    def test_tj_without_operand_with_text_content_off_the_page(self):
        viewer = SimplePDFViewer(BytesIO(build_pdf(b"BT Tj ET")))
        viewer.render()
        self.assertEqual(viewer.canvas.strings, [])


class ActualTextTests(unittest.TestCase):

    def test_utf8_with_byte_order_mark_is_decoded_as_utf8(self):
        decode = simple.TextOperatorsMixin._decode_actual_text
        self.assertEqual(decode(b"\xef\xbb\xbf\xc3\xa9"), "\u00e9")
        self.assertEqual(decode(b"\xfe\xff\x00A"), "A")


class FailedRenderTests(unittest.TestCase):

    def test_render_after_a_failure_does_not_duplicate_text(self):
        viewer = SimplePDFViewer(BytesIO(build_pdf(
            b"BT /F1 12 Tf (A) Tj (B) Tj ET q")))
        original = viewer.decode_string
        calls = []

        def failing_once(*args, **kwargs):
            calls.append(1)
            if len(calls) == 2:
                raise ExtractionException("transient")
            return original(*args, **kwargs)

        with patch.object(viewer, "decode_string", failing_once):
            with self.assertRaises(ExtractionException):
                viewer.render()
        self.assertEqual(viewer.canvas.strings, ["A"])
        viewer.render()
        self.assertEqual(viewer.canvas.strings, ["A", "B"])
        self.assertEqual(len(viewer.gss), 2)


if __name__ == "__main__":
    unittest.main()
