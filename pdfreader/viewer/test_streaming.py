from collections import OrderedDict
import json
import os
import unittest
from io import BytesIO
from unittest.mock import patch

from pdfreader import (
    ExtractionCategories,
    SimplePDFViewer,
)
from pdfreader.exceptions import NavigationException, ResourceException
from pdfreader.viewer.pdfviewer import PDFViewer

from .test_glyph_diagnostics import _pdf, _stream, glyph_diagnostic_pdf


SAMPLES_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(__file__))),
    "doc",
    "examples",
    "pdfs",
)


def _pdf_after_clean_page(objects):
    """Insert a well-formed page 1 so the viewer can open the document."""
    objects[2] = objects[2].replace(
        b"/Kids [3 0 R]", b"/Kids [20 0 R 3 0 R]"
    ).replace(b"/Count 1", b"/Count 2")
    objects[20] = (
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 10 10] "
        b"/Contents 21 0 R >>"
    )
    objects[21] = _stream(b"BT ET")
    return _pdf(objects)


def simple_font_diagnostic_pdf():
    objects = OrderedDict()
    objects[1] = b"<< /Type /Catalog /Pages 2 0 R >>"
    objects[2] = b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>"
    objects[3] = (
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 100 100] "
        b"/Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>"
    )
    objects[4] = _stream(b"BT /F1 12 Tf <02> Tj ET")
    objects[5] = b"<< /Type /Font /Subtype /Type1 /BaseFont /Unknown >>"
    return _pdf(objects)


def selective_resources_pdf():
    objects = OrderedDict()
    objects[1] = b"<< /Type /Catalog /Pages 2 0 R >>"
    objects[2] = (
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 "
        b"/Resources << /Font << /Inherited 5 0 R >> >> >>"
    )
    objects[3] = (
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 100 100] "
        b"/Resources << /ExtGState << /GS1 8 0 R >> "
        b"/XObject << /Im 6 0 R /Unused 7 0 R >> >> "
        b"/Contents 4 0 R >>"
    )
    objects[4] = _stream(b"/GS1 gs BT <80> Tj ET /Im Do")
    objects[5] = (
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica "
        b"/Encoding /WinAnsiEncoding >>"
    )
    objects[6] = _stream(
        b"\x00",
        prefix=(
            b"/Type /XObject /Subtype /Image /Width 1 /Height 1 "
            b"/ColorSpace /DeviceGray /BitsPerComponent 8"
        ),
    )
    objects[7] = _stream(
        b"not decoded",
        prefix=(
            b"/Type /XObject /Subtype /Image /Width 1 /Height 1 "
            b"/ColorSpace /DeviceGray /BitsPerComponent 8 "
            b"/Filter /NotARealFilter"
        ),
    )
    objects[8] = b"<< /Font [/Inherited 12] >>"
    return _pdf(objects)


def malformed_optional_resource_pdf():
    objects = OrderedDict()
    objects[1] = b"<< /Type /Catalog /Pages 2 0 R >>"
    objects[2] = b"<< /Type /Pages /Kids [3 0 R 6 0 R] /Count 2 >>"
    objects[3] = (
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 10 10] "
        b"/Contents 4 0 R >>"
    )
    objects[4] = _stream(b"BT ET")
    objects[6] = (
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 10 10] "
        b"/Resources << /XObject 9 >> /Contents 7 0 R "
        b"/Annots [8 0 R] >>"
    )
    objects[7] = _stream(b"BT ET")
    objects[8] = b"<< /Type /Annot /Subtype /Text /Rect [0 0 1 1] >>"
    return _pdf(objects)


def forms_only_pdf():
    objects = OrderedDict()
    objects[1] = b"<< /Type /Catalog /Pages 2 0 R >>"
    objects[2] = b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>"
    objects[3] = (
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 10 10] "
        b"/Resources << /Font << /Bad (notfont) >> "
        b"/XObject << /Fm 5 0 R /Im 6 0 R >> >> /Contents 4 0 R >>"
    )
    objects[4] = _stream(b"BT /Bad 10 Tf <00> Tj ET /Fm Do /Im Do")
    objects[5] = _stream(
        b"BT ET",
        prefix=b"/Type /XObject /Subtype /Form /BBox [0 0 10 10]",
    )
    objects[6] = _stream(
        b"\x00",
        prefix=(
            b"/Type /XObject /Subtype /Image /Width 1 /Height 1 "
            b"/ColorSpace /DeviceGray /BitsPerComponent 8"
        ),
    )
    return _pdf(objects)


def forms_with_malformed_unused_font_pdf():
    objects = OrderedDict()
    objects[1] = b"<< /Type /Catalog /Pages 2 0 R >>"
    objects[2] = b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>"
    objects[3] = (
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 10 10] "
        b"/Resources << /Font 9 /XObject << /Fm 5 0 R >> >> "
        b"/Contents 4 0 R >>"
    )
    objects[4] = _stream(b"/Fm Do")
    objects[5] = _stream(
        b"BT ET",
        prefix=b"/Type /XObject /Subtype /Form /BBox [0 0 10 10]",
    )
    objects[9] = b"9"
    return _pdf_after_clean_page(objects)


def malformed_selected_resource_pdf(resource, content):
    objects = OrderedDict()
    objects[1] = b"<< /Type /Catalog /Pages 2 0 R >>"
    objects[2] = b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>"
    objects[3] = (
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 10 10] "
        b"/Resources " + resource + b" /Contents 4 0 R >>"
    )
    objects[4] = _stream(content)
    objects[9] = b"9"
    return _pdf_after_clean_page(objects)


def malformed_form_xobject_pdf():
    objects = OrderedDict()
    objects[1] = b"<< /Type /Catalog /Pages 2 0 R >>"
    objects[2] = b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>"
    objects[3] = (
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 10 10] "
        b"/Resources << /XObject << /Fm 5 0 R /Im 6 0 R >> >> "
        b"/Contents 4 0 R >>"
    )
    objects[4] = _stream(b"/Fm Do /Im Do")
    objects[5] = _stream(
        b"not decoded",
        prefix=(
            b"/Type /XObject /Subtype /Form /BBox [0 0 10 10] "
            b"/Filter /NotARealFilter"
        ),
    )
    objects[6] = _stream(
        b"\x00",
        prefix=(
            b"/Type /XObject /Subtype /Image /Width 1 /Height 1 "
            b"/ColorSpace /DeviceGray /BitsPerComponent 8"
        ),
    )
    return _pdf(objects)


def malformed_form_procset_pdf():
    objects = OrderedDict()
    objects[1] = b"<< /Type /Catalog /Pages 2 0 R >>"
    objects[2] = b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>"
    objects[3] = (
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 10 10] "
        b"/Resources << /XObject << /Fm 5 0 R >> >> /Contents 4 0 R >>"
    )
    objects[4] = _stream(b"/Fm Do")
    objects[5] = _stream(
        b"BT ET",
        prefix=(
            b"/Type /XObject /Subtype /Form /BBox [0 0 10 10] "
            b"/Resources << /ProcSet [9] >>"
        ),
    )
    return _pdf(objects)


def malformed_first_page_resource_pdf():
    objects = OrderedDict()
    objects[1] = b"<< /Type /Catalog /Pages 2 0 R >>"
    objects[2] = b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>"
    objects[3] = (
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 10 10] "
        b"/Resources << /Font 9 >> /Contents 4 0 R >>"
    )
    objects[4] = _stream(b"BT ET")
    objects[9] = b"9"
    return _pdf(objects)


def malformed_form_font_resources_pdf():
    objects = OrderedDict()
    objects[1] = b"<< /Type /Catalog /Pages 2 0 R >>"
    objects[2] = b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>"
    objects[3] = (
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 10 10] "
        b"/Resources << /XObject << /Fm 5 0 R >> >> /Contents 4 0 R >>"
    )
    objects[4] = _stream(b"/Fm Do")
    objects[5] = _stream(
        b"BT ET",
        prefix=(
            b"/Type /XObject /Subtype /Form /BBox [0 0 10 10] "
            b"/Resources << /Font 9 >>"
        ),
    )
    objects[9] = b"9"
    return _pdf(objects)


def optional_content_text_annotation_pdf():
    objects = OrderedDict()
    objects[1] = b"<< /Type /Catalog /Pages 2 0 R >>"
    objects[2] = b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>"
    objects[3] = (
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 100 100] "
        b"/Resources << /Font << /F1 5 0 R >> "
        b"/Properties << /MC0 6 0 R >> "
        b"/XObject 9 >> /Contents 4 0 R /Annots [7 0 R] >>"
    )
    objects[4] = _stream(b"/OC /MC0 BDC BT /F1 12 Tf <80> Tj ET EMC")
    objects[5] = (
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica "
        b"/Encoding /WinAnsiEncoding >>"
    )
    objects[6] = b"<< /Type /OCG /Name (Layer) >>"
    objects[7] = b"<< /Type /Annot /Subtype /Text /Rect [0 0 1 1] >>"
    objects[9] = b"9"
    return _pdf_after_clean_page(objects)


class StreamingViewerTests(unittest.TestCase):

    @staticmethod
    def canvas_facts(canvas):
        return (
            list(canvas.strings),
            list(canvas.grouped_strings),
            canvas.text_content,
            dict(
                (name, image.stream)
                for name, image in canvas.images.items()
            ),
            dict(
                (name, StreamingViewerTests.canvas_facts(form))
                for name, form in canvas.forms.items()
            ),
            [image.data for image in canvas.inline_images],
            None if canvas.annotations is None else list(canvas.annotations),
        )

    def open_viewer(self, filename="library-annual-report.pdf"):
        file_descriptor = open(os.path.join(SAMPLES_DIR, filename), "rb")
        self.addCleanup(file_descriptor.close)
        return SimplePDFViewer(file_descriptor)

    def test_text_records_match_existing_canvas_interpretation(self):
        expected_viewer = self.open_viewer()
        expected = []
        for canvas in expected_viewer:
            expected.append((list(canvas.strings), list(canvas.grouped_strings)))

        viewer = self.open_viewer()
        pages = viewer.stream_pages(ExtractionCategories.TEXT)
        observed = []
        for page in pages:
            observed.append((
                page.page_number,
                page[ExtractionCategories.TEXT]["strings"],
                page[ExtractionCategories.TEXT]["grouped_strings"],
            ))
            self.assertEqual(0, len(viewer._canvas_cache))
            self.assertLessEqual(len(viewer._pages), 1)

        self.assertEqual(list(range(1, len(expected) + 1)), [
            page[0] for page in observed
        ])
        self.assertEqual(
            expected,
            [
                (page[1], page[2])
                for page in observed
            ],
        )

    def test_text_uses_inherited_font_without_resolving_xobjects(self):
        viewer = SimplePDFViewer(BytesIO(selective_resources_pdf()))

        pages = viewer.stream_pages(ExtractionCategories.TEXT)
        page = next(pages)

        self.assertEqual(["€"], page[ExtractionCategories.TEXT]["strings"])
        self.assertEqual({}, viewer.resources.XObject)
        pages.close()

    def test_ordinary_viewer_keeps_eager_resource_maps_and_errors(self):
        viewer = SimplePDFViewer(BytesIO(selective_resources_pdf()))

        self.assertIsInstance(viewer.resources.Font, dict)
        self.assertIsInstance(viewer.resources.XObject, dict)
        viewer = SimplePDFViewer(BytesIO(malformed_optional_resource_pdf()))
        with self.assertRaises(ResourceException):
            viewer.navigate(2)

    def test_images_resolve_only_referenced_xobjects(self):
        viewer = SimplePDFViewer(BytesIO(selective_resources_pdf()))
        resolved = []
        original_build = viewer.doc.build

        def record_build(obj, *args, **kwargs):
            number = getattr(obj, "num", None)
            if number in (6, 7):
                resolved.append(number)
            return original_build(obj, *args, **kwargs)

        with patch.object(viewer.doc, "build", side_effect=record_build):
            pages = viewer.stream_pages(ExtractionCategories.IMAGES)
            page = next(pages)

        self.assertEqual(
            ["Im"],
            [item["name"] for item in page[ExtractionCategories.IMAGES]["xobjects"]],
        )
        self.assertIn(6, resolved)
        self.assertNotIn(7, resolved)
        pages.close()

    def test_malformed_unused_xobject_does_not_fail_text_mode(self):
        viewer = SimplePDFViewer(BytesIO(selective_resources_pdf()))

        page = next(viewer.stream_pages(ExtractionCategories.TEXT))

        self.assertEqual(
            ["€"], page[ExtractionCategories.TEXT]["strings"]
        )

    def test_forms_mode_skips_unrelated_page_resources(self):
        viewer = SimplePDFViewer(BytesIO(forms_only_pdf()))

        pages = viewer.stream_pages(ExtractionCategories.FORMS)
        self.addCleanup(pages.close)
        page = next(pages)

        self.assertEqual(1, len(page[ExtractionCategories.FORMS]))
        self.assertNotIn(ExtractionCategories.TEXT, page)
        self.assertEqual({}, viewer.resources.Font)

    def test_forms_mode_skips_malformed_unused_font(self):
        viewer = SimplePDFViewer(
            BytesIO(forms_with_malformed_unused_font_pdf())
        )

        page = next(viewer.stream_pages(
            ExtractionCategories.FORMS, start_page=2
        ))

        self.assertEqual(1, len(page[ExtractionCategories.FORMS]))

    def test_forms_mode_cleanup_restores_ordinary_strict_viewer(self):
        viewer = SimplePDFViewer(
            BytesIO(forms_with_malformed_unused_font_pdf())
        )
        pages = viewer.stream_pages(
            ExtractionCategories.FORMS, start_page=2
        )
        next(pages)

        pages.close()

        self.assertIsNone(viewer._extraction_intent)
        self.assertEqual(1, viewer.current_page_number)
        viewer.render()
        with self.assertRaises(ResourceException):
            viewer.navigate(2)
        viewer.close()

    def test_forms_mode_exhaustion_restores_ordinary_strict_viewer(self):
        viewer = SimplePDFViewer(
            BytesIO(forms_with_malformed_unused_font_pdf())
        )

        pages = viewer.stream_pages(
            ExtractionCategories.FORMS, start_page=2
        )
        self.assertEqual(1, len(list(pages)))
        self.assertIsNone(viewer._extraction_intent)
        self.assertEqual(1, viewer.current_page_number)
        viewer.close()

    def test_second_iterator_works_after_close(self):
        viewer = SimplePDFViewer(
            BytesIO(forms_with_malformed_unused_font_pdf())
        )
        for _ in range(2):
            pages = viewer.stream_pages(
                ExtractionCategories.FORMS, start_page=2
            )
            self.assertEqual(1, len(next(pages)[ExtractionCategories.FORMS]))
            pages.close()
        viewer.close()

    def test_selected_malformed_resource_fails_when_used(self):
        viewer = SimplePDFViewer(
            BytesIO(malformed_selected_resource_pdf(
                b"<< /Font 9 >>",
                b"BT /Bad 10 Tf <00> Tj ET",
            ))
        )

        with self.assertRaises(ResourceException):
            next(viewer.stream_pages(
                ExtractionCategories.TEXT, start_page=2
            ))
        self.assertIsNone(viewer._extraction_intent)
        self.assertIsNone(viewer._streaming_iterator)
        viewer.close()

    def test_restore_error_does_not_mask_original_extraction_error(self):
        viewer = SimplePDFViewer(
            BytesIO(malformed_selected_resource_pdf(
                b"<< /Font 9 >>",
                b"BT /Bad 10 Tf <00> Tj ET",
            ))
        )
        original = PDFViewer.after_navigate

        def after_navigate(this, number):
            if this._extraction_intent is None:
                raise OSError("restore failed")
            return original(this, number)

        with patch.object(PDFViewer, "after_navigate", after_navigate):
            with self.assertRaises(ResourceException):
                next(viewer.stream_pages(
                    ExtractionCategories.TEXT, start_page=2
                ))
        self.assertIsNone(viewer._streaming_iterator)
        with self.assertRaises(NavigationException):
            viewer.render()

    def _parked_viewer(self):
        """Viewer parked on a page whose ordinary navigation failed."""
        viewer = SimplePDFViewer(
            BytesIO(forms_with_malformed_unused_font_pdf())
        )
        with self.assertRaises(ResourceException):
            viewer.navigate(2)
        self.assertEqual(2, viewer.current_page_number)
        return viewer

    def test_exhaustion_with_failed_restore_returns_all_records(self):
        viewer = self._parked_viewer()

        with self.assertLogs("pdfreader.streaming", level="WARNING"):
            pages = list(viewer.stream_pages(ExtractionCategories.TEXT))

        self.assertEqual([1, 2], [page.page_number for page in pages])
        self.assertIsNone(viewer._streaming_iterator)
        self.assertIsNone(viewer._extraction_intent)

    def test_close_with_failed_restore_is_quiet(self):
        viewer = self._parked_viewer()
        pages = viewer.stream_pages(ExtractionCategories.TEXT)
        next(pages)

        with self.assertLogs("pdfreader.streaming", level="WARNING"):
            pages.close()

        self.assertIsNone(viewer._streaming_iterator)

    def test_with_block_keeps_user_exception_when_restore_fails(self):
        viewer = self._parked_viewer()

        with self.assertLogs("pdfreader.streaming", level="WARNING"):
            with self.assertRaises(KeyError):
                with viewer.stream_pages(ExtractionCategories.TEXT) as pages:
                    next(pages)
                    raise KeyError("user")

    def test_failed_restore_render_raises_until_navigate(self):
        viewer = self._parked_viewer()
        with self.assertLogs("pdfreader.streaming", level="WARNING"):
            list(viewer.stream_pages(ExtractionCategories.TEXT))

        with self.assertRaises(NavigationException):
            viewer.render()
        viewer.navigate(1)
        viewer.render()

        pages = viewer.stream_pages(ExtractionCategories.TEXT)
        self.assertEqual(1, next(pages).page_number)
        pages.close()
        self.assertEqual(1, viewer.current_page_number)

    def test_invalid_selected_resource_array_is_focused_error(self):
        viewer = SimplePDFViewer(
            BytesIO(malformed_selected_resource_pdf(
                b"<< /XObject [/Im] >>",
                b"/Im Do",
            ))
        )

        with self.assertRaises(ResourceException):
            next(viewer.stream_pages(
                ExtractionCategories.IMAGES, start_page=2
            ))
        viewer.close()

    def test_ordinary_viewer_rejects_malformed_first_page_resources(self):
        with self.assertRaises(ResourceException):
            SimplePDFViewer(BytesIO(malformed_first_page_resource_pdf()))

    def test_ordinary_render_rejects_malformed_form_resources(self):
        viewer = SimplePDFViewer(BytesIO(malformed_form_font_resources_pdf()))

        with self.assertRaises(ResourceException):
            viewer.render()
        viewer.close()

    def test_full_rendering_stream_rejects_malformed_form_procset(self):
        viewer = SimplePDFViewer(BytesIO(malformed_form_procset_pdf()))

        with self.assertRaises(ResourceException):
            next(viewer.stream_pages(ExtractionCategories.FULL_RENDERING))
        viewer.close()

    def test_images_mode_skips_form_xobjects(self):
        viewer = SimplePDFViewer(BytesIO(malformed_form_xobject_pdf()))

        page = next(viewer.stream_pages(ExtractionCategories.IMAGES))

        self.assertEqual(
            ["Im"],
            [item["name"] for item in page[ExtractionCategories.IMAGES]["xobjects"]],
        )

    def test_annotations_mode_does_not_decode_page_content(self):
        viewer = self.open_viewer("annotated-garden-notice.pdf")

        pages = viewer.stream_pages(ExtractionCategories.ANNOTATIONS)
        page = next(pages)

        self.assertEqual(3, len(page[ExtractionCategories.ANNOTATIONS]))
        self.assertEqual(b"", viewer.stream)
        self.assertEqual({}, viewer.resources.Font)
        pages.close()

    def test_malformed_optional_resource_does_not_corrupt_cleanup(self):
        viewer = SimplePDFViewer(BytesIO(malformed_optional_resource_pdf()))
        pages = viewer.stream_pages(
            ExtractionCategories.ANNOTATIONS,
            start_page=2,
        )

        page = next(pages)
        pages.close()

        self.assertEqual(
            ["Text"],
            [item["subtype"] for item in page[ExtractionCategories.ANNOTATIONS]],
        )
        self.assertIsNone(viewer._extraction_intent)
        self.assertEqual(b"BT ET", viewer.stream)
        self.assertEqual({}, viewer.resources.XObject)
        viewer.render()
        viewer.close()

    def test_annotations_and_text_with_optional_content_properties(self):
        viewer = SimplePDFViewer(BytesIO(optional_content_text_annotation_pdf()))

        pages = viewer.stream_pages([
            ExtractionCategories.ANNOTATIONS,
            ExtractionCategories.TEXT,
        ], start_page=2)
        page = next(pages)
        pages.close()

        self.assertEqual(
            ["\u20ac"], page[ExtractionCategories.TEXT]["strings"]
        )
        self.assertEqual(
            ["Text"],
            [item["subtype"] for item in page[ExtractionCategories.ANNOTATIONS]],
        )

    def test_failed_restore_does_not_allow_silent_empty_render(self):
        viewer = SimplePDFViewer(BytesIO(forms_only_pdf()))
        original = PDFViewer.after_navigate
        failing = []

        def after_navigate(this, number):
            if failing and this._extraction_intent is None:
                raise OSError("restore failed")
            return original(this, number)

        pages = viewer.stream_pages(ExtractionCategories.ANNOTATIONS)
        with patch.object(PDFViewer, "after_navigate", after_navigate):
            next(pages)
            failing.append(True)
            with self.assertLogs("pdfreader.streaming", level="WARNING"):
                pages.close()
            failing.pop()

        self.assertIsNone(viewer._extraction_intent)
        self.assertIsNone(viewer._streaming_iterator)
        with self.assertRaises(NavigationException):
            viewer.render()

    def test_full_rendering_stream_matches_default_rendering(self):
        expected_viewer = self.open_viewer("little-heron-lighthouse-images.pdf")
        expected_viewer.render()
        expected = self.canvas_facts(expected_viewer.canvas)

        viewer = self.open_viewer("little-heron-lighthouse-images.pdf")
        page = next(viewer.stream_pages(ExtractionCategories.FULL_RENDERING))

        self.assertEqual(
            expected,
            self.canvas_facts(page[ExtractionCategories.FULL_RENDERING]),
        )

    def test_categories_are_selected_and_default_records_are_json_safe(self):
        viewer = self.open_viewer("little-heron-lighthouse-images.pdf")
        page = next(viewer.stream_pages((
            ExtractionCategories.TEXT,
            ExtractionCategories.IMAGES,
            ExtractionCategories.ANNOTATIONS,
        )))

        self.assertEqual(
            (
                ExtractionCategories.TEXT,
                ExtractionCategories.IMAGES,
                ExtractionCategories.ANNOTATIONS,
            ),
            page.categories,
        )
        self.assertIn("xobjects", page[ExtractionCategories.IMAGES])
        self.assertNotIn(ExtractionCategories.FORMS, page)
        json.dumps(page)

    def test_forms_and_metadata_are_plain_records(self):
        viewer = self.open_viewer("maple-hollow-registration-packet.pdf")
        page = next(viewer.stream_pages((
            ExtractionCategories.FORMS,
            ExtractionCategories.METADATA,
        )))

        self.assertIsInstance(page[ExtractionCategories.FORMS], list)
        self.assertIn(ExtractionCategories.METADATA, page)
        json.dumps(page)

    def test_diagnostics_are_page_local_and_released_after_each_record(self):
        viewer = SimplePDFViewer(BytesIO(glyph_diagnostic_pdf()))
        viewer.render()
        pages = viewer.stream_pages(ExtractionCategories.DIAGNOSTICS)
        page = next(pages)

        self.assertEqual(2, len(page[ExtractionCategories.DIAGNOSTICS]))
        self.assertEqual(0, len(viewer.glyph_diagnostics))
        json.dumps(page)

        pages.close()
        self.assertFalse(viewer.glyph_diagnostics.enabled)

    def test_diagnostics_rebuild_decoders_after_an_ordinary_render(self):
        viewer = SimplePDFViewer(BytesIO(simple_font_diagnostic_pdf()))
        viewer.render()
        pages = viewer.stream_pages(ExtractionCategories.DIAGNOSTICS)

        page = next(pages)

        self.assertEqual(1, len(page[ExtractionCategories.DIAGNOSTICS]))
        pages.close()

    def test_full_rendering_is_explicit_and_owned_by_the_record(self):
        viewer = self.open_viewer()
        page = next(viewer.stream_pages(ExtractionCategories.FULL_RENDERING))

        self.assertIsNot(page[ExtractionCategories.FULL_RENDERING], viewer.canvas)
        self.assertEqual([], viewer.canvas.strings)

    def test_close_supports_early_termination_without_closing_viewer(self):
        viewer = self.open_viewer()
        pages = viewer.stream_pages()

        first = next(pages)
        pages.close()

        self.assertEqual(1, first.page_number)
        self.assertTrue(pages.closed)
        self.assertEqual(0, len(viewer._canvas_cache))
        self.assertFalse(viewer.closed)
        with self.assertRaises(StopIteration):
            next(pages)

    def test_stream_clears_caller_caches_and_restores_previous_page(self):
        # Documented in doc/streaming.rst: streaming drops the caller's
        # cached canvases and returns the viewer to its previous page.
        viewer = self.open_viewer()
        viewer.navigate(2)
        viewer.render()
        self.assertGreater(len(viewer._canvas_cache), 0)

        with viewer.stream_pages(start_page=3) as pages:
            next(pages)
        self.assertEqual(0, len(viewer._canvas_cache))
        self.assertEqual(2, viewer.current_page_number)
        self.assertEqual([], viewer.canvas.strings)
        viewer.render()
        self.assertTrue(viewer.canvas.strings)

    def test_overlapping_streams_are_rejected(self):
        viewer = self.open_viewer()
        pages = viewer.stream_pages()

        with self.assertRaises(RuntimeError):
            viewer.stream_pages()

        pages.close()
        pages = viewer.stream_pages()
        next(pages)
        pages.close()

    def test_interrupted_navigation_releases_stream_state(self):
        viewer = self.open_viewer()

        def interrupt(unused_page_number):
            raise KeyboardInterrupt()

        viewer.navigate = interrupt
        pages = viewer.stream_pages(ExtractionCategories.DIAGNOSTICS)

        with self.assertRaises(KeyboardInterrupt):
            next(pages)

        self.assertTrue(pages.closed)
        self.assertFalse(viewer.glyph_diagnostics.enabled)
        self.assertIsNone(getattr(viewer, "_streaming_iterator", None))

    def test_context_manager_closes_after_early_break(self):
        viewer = self.open_viewer()
        with viewer.stream_pages() as pages:
            next(pages)
        self.assertTrue(pages.closed)
        self.assertEqual(0, len(viewer._canvas_cache))

    def assert_viewer_is_back_in_ordinary_mode(self, viewer):
        # a new stream works and an ordinary render is complete again
        with viewer.stream_pages() as pages:
            next(pages)
        viewer.navigate(1)
        viewer.render()
        self.assertTrue(viewer.canvas.strings)
        self.assertIsNone(viewer._extraction_intent)

    def test_abandoned_iterator_does_not_wedge_the_viewer(self):
        import gc
        import itertools

        viewer = self.open_viewer()
        for _ in viewer.stream_pages(ExtractionCategories.IMAGES):
            break
        gc.collect()
        self.assert_viewer_is_back_in_ordinary_mode(viewer)

        pages = viewer.stream_pages()
        next(pages)
        del pages
        gc.collect()
        self.assert_viewer_is_back_in_ordinary_mode(viewer)

        def first_record(v):
            for record in v.stream_pages():
                return record

        self.assertEqual(1, first_record(viewer).page_number)
        self.assert_viewer_is_back_in_ordinary_mode(viewer)

        list(itertools.islice(viewer.stream_pages(), 1))
        self.assert_viewer_is_back_in_ordinary_mode(viewer)

    def test_live_iterator_still_blocks_a_second_one(self):
        import gc

        viewer = self.open_viewer()
        pages = viewer.stream_pages()
        next(pages)
        gc.collect()
        with self.assertRaises(RuntimeError):
            viewer.stream_pages()
        pages.close()
        viewer.stream_pages().close()

    def test_invalid_categories_and_start_page_fail_early(self):
        viewer = self.open_viewer()
        with self.assertRaises(ValueError):
            viewer.stream_pages("unknown")
        with self.assertRaises(ValueError):
            viewer.stream_pages(start_page=0)

    def test_malformed_input_keeps_existing_parse_error(self):
        with self.assertRaises(TypeError):
            SimplePDFViewer(BytesIO(b"%PDF-1.4\ntruncated")).stream_pages()


if __name__ == "__main__":
    unittest.main()
