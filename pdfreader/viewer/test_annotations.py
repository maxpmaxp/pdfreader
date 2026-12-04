import os
import unittest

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
        self.assertIs(viewer.annotations, viewer.canvas.annotations)

    def test_page_without_annotations_uses_none(self):
        viewer = self.open_viewer("library-annual-report.pdf")

        self.assertIsNone(viewer.canvas.annotations)
        self.assertIsNone(viewer.annotations)
        viewer.render()
        self.assertIsNone(viewer.canvas.annotations)

    def test_cached_canvases_retain_their_page_annotations(self):
        viewer = self.open_viewer("library-annual-report.pdf")
        viewer.current_page["Annots"] = ["page one"]
        viewer.navigate(1)
        viewer.render()
        page_one_canvas = viewer.canvas.copy()
        page_one_annotations = viewer.annotations

        viewer.navigate(2)
        viewer.current_page["Annots"] = ["page two"]
        viewer.navigate(2)
        viewer.render()
        page_two_canvas = viewer.canvas.copy()

        self.assertEqual(page_one_canvas.annotations, ["page one"])
        self.assertIs(page_one_canvas.annotations, page_one_annotations)
        self.assertEqual(page_two_canvas.annotations, ["page two"])
        self.assertIs(viewer.annotations, page_two_canvas.annotations)

        viewer.navigate(1)
        viewer.render()
        self.assertEqual(viewer.canvas.annotations, ["page one"])
        self.assertIs(viewer.annotations, page_one_annotations)


if __name__ == "__main__":
    unittest.main()
