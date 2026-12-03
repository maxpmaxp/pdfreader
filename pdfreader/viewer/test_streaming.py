from collections import OrderedDict
import json
import os
import unittest
from io import BytesIO

from pdfreader import (
    ExtractionCategories,
    SimplePDFViewer,
)

from .test_glyph_diagnostics import _pdf, _stream, glyph_diagnostic_pdf


SAMPLES_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(__file__))),
    "doc",
    "examples",
    "pdfs",
)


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


class StreamingViewerTests(unittest.TestCase):

    def open_viewer(self, filename="tutorial-example.pdf"):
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

    def test_categories_are_selected_and_default_records_are_json_safe(self):
        viewer = self.open_viewer("example-image-xobject.pdf")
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
        viewer = self.open_viewer("example-form.pdf")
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
