import os
import unittest
import warnings

from pdfreader import SimplePDFViewer


SAMPLES_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(__file__))),
    "doc",
    "examples",
    "pdfs",
)


class CanvasAnnotationsTestCase(unittest.TestCase):

    def open_viewer(self, filename):
        file_descriptor = open(os.path.join(SAMPLES_DIR, filename), "rb")
        self.addCleanup(file_descriptor.close)
        return SimplePDFViewer(file_descriptor)

    def test_current_page_annotations_are_available_on_canvas(self):
        viewer = self.open_viewer("annotated-garden-notice.pdf")

        self.assertEqual(len(viewer.canvas.annotations), 3)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", DeprecationWarning)
            self.assertIs(viewer.annotations, viewer.canvas.annotations)

    def test_page_without_annotations_uses_none(self):
        viewer = self.open_viewer("library-annual-report.pdf")

        self.assertIsNone(viewer.canvas.annotations)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", DeprecationWarning)
            self.assertIsNone(viewer.annotations)
        viewer.render()
        self.assertIsNone(viewer.canvas.annotations)

    def test_cached_canvases_retain_their_page_annotations(self):
        viewer = self.open_viewer("library-annual-report.pdf")
        viewer.current_page["Annots"] = ["page one"]
        viewer.navigate(1)
        viewer.render()
        page_one_canvas = viewer.canvas.copy()
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", DeprecationWarning)
            page_one_annotations = viewer.annotations

        viewer.navigate(2)
        viewer.current_page["Annots"] = ["page two"]
        viewer.navigate(2)
        viewer.render()
        page_two_canvas = viewer.canvas.copy()

        self.assertEqual(page_one_canvas.annotations, ["page one"])
        self.assertIs(page_one_canvas.annotations, page_one_annotations)
        self.assertEqual(page_two_canvas.annotations, ["page two"])
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", DeprecationWarning)
            self.assertIs(viewer.annotations, page_two_canvas.annotations)

        viewer.navigate(1)
        viewer.render()
        self.assertEqual(viewer.canvas.annotations, ["page one"])
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", DeprecationWarning)
            self.assertIs(viewer.annotations, page_one_annotations)


class DeprecatedAnnotationsAliasTestCase(unittest.TestCase):

    def open_viewer(self, **kwargs):
        file_descriptor = open(
            os.path.join(SAMPLES_DIR, "annotated-garden-notice.pdf"), "rb"
        )
        self.addCleanup(file_descriptor.close)
        return SimplePDFViewer(file_descriptor, **kwargs)

    def test_reading_the_alias_warns_at_the_caller(self):
        viewer = self.open_viewer()

        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            value = viewer.annotations

        self.assertIs(value, viewer.canvas.annotations)
        self.assertEqual(len(caught), 1)
        self.assertTrue(issubclass(caught[0].category, DeprecationWarning))
        self.assertIn("canvas.annotations", str(caught[0].message))
        self.assertEqual(caught[0].filename, __file__.replace(".pyc", ".py"))

    def test_alias_is_reported_once_per_call_site_by_default_filters(self):
        viewer = self.open_viewer()

        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("default")
            for _ in range(3):
                viewer.annotations

        self.assertEqual(len(caught), 1)

    def test_intent_without_annotations_falls_back_to_the_page(self):
        from ..intent import ExtractionIntent
        viewer = self.open_viewer()
        viewer._extraction_intent = ExtractionIntent(["text"])
        viewer.navigate(1)

        self.assertIsNone(viewer.canvas.annotations)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", DeprecationWarning)
            self.assertEqual(len(viewer.annotations), 3)


if __name__ == "__main__":
    unittest.main()
