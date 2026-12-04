import os
import gc
import unittest
import weakref

from pdfreader import CacheLimits, SimplePDFViewer
from pdfreader.types.objects import Page


SAMPLES_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(__file__))),
    "doc",
    "examples",
    "pdfs",
)


class BoundedViewerCacheTests(unittest.TestCase):

    def open_viewer(self, limits=None):
        file_descriptor = open(
            os.path.join(SAMPLES_DIR, "library-annual-report.pdf"), "rb"
        )
        self.addCleanup(file_descriptor.close)
        return SimplePDFViewer(file_descriptor, cache_limits=limits)

    def test_defaults_retain_pages_and_canvases(self):
        viewer = self.open_viewer()
        viewer.render()
        viewer.navigate(2)
        viewer.render()

        self.assertEqual(2, len(viewer._pages))
        self.assertEqual(2, len(viewer._canvas_cache))
        self.assertIsNone(viewer.cache_statistics["pages"]["max_size"])
        self.assertIsNone(viewer.cache_statistics["canvases"]["max_size"])

    def test_bounded_eviction_preserves_rendered_output(self):
        limits = CacheLimits(
            resolved_objects=16,
            registry_objects=24,
            decoders=2,
            cmaps=2,
            pages=1,
            canvases=1,
        )
        viewer = self.open_viewer(limits)
        viewer.render()
        first_strings = list(viewer.canvas.strings)

        viewer.navigate(2)
        viewer.render()
        viewer.navigate(1)
        viewer.render()

        self.assertEqual(first_strings, viewer.canvas.strings)
        self.assertLessEqual(len(viewer.doc._resolved_objects), 16)
        self.assertLessEqual(len(viewer.doc.registry.known_indirect_objects), 24)
        self.assertLessEqual(len(viewer._decoder_cache.decoders), 2)
        self.assertLessEqual(len(viewer._decoder_cache.cmaps), 2)
        self.assertEqual(1, len(viewer._pages))
        self.assertEqual(1, len(viewer._canvas_cache))
        self.assertGreater(viewer.cache_statistics["pages"]["evictions"], 0)
        self.assertGreater(viewer.cache_statistics["canvases"]["evictions"], 0)

    def test_clear_caches_keeps_current_page_usable(self):
        viewer = self.open_viewer(CacheLimits(pages=2, canvases=2))
        viewer.render()
        page = viewer.current_page
        expected = (
            list(viewer.canvas.strings),
            list(viewer.canvas.grouped_strings),
            viewer.canvas.text_content,
            dict(viewer.canvas.images),
            sorted(viewer.canvas.forms),
            list(viewer.canvas.inline_images),
        )

        viewer.clear_caches()

        self.assertIs(page, viewer.current_page)
        self.assertEqual(1, len(viewer._pages))
        self.assertEqual(0, len(viewer._canvas_cache))
        self.assertEqual([], viewer.canvas.strings)
        self.assertEqual("", viewer.canvas.text_content)
        viewer.render()
        self.assertEqual(expected, (
            viewer.canvas.strings,
            viewer.canvas.grouped_strings,
            viewer.canvas.text_content,
            viewer.canvas.images,
            sorted(viewer.canvas.forms),
            viewer.canvas.inline_images,
        ))

    def test_bounded_page_index_does_not_retain_evicted_page_wrappers(self):
        limits = CacheLimits(
            resolved_objects=1,
            registry_objects=4,
            pages=1,
            canvases=1,
        )
        viewer = self.open_viewer(limits)
        first_page = weakref.ref(viewer.current_page)

        for number in range(2, 13):
            viewer.navigate(number)

        gc.collect()

        self.assertIsNone(first_page())
        self.assertTrue(all(
            not hasattr(source, 'doc')
            for source in viewer.doc._page_tree_index._pages
        ))
        viewer.navigate(1)
        self.assertEqual(1, viewer.current_page_number)

    def test_without_page_limit_index_retains_page_wrappers_until_cleared(self):
        # Documented in doc/large-files.rst: bounded memory needs ``pages``.
        viewer = self.open_viewer(CacheLimits(resolved_objects=1))
        first_page = weakref.ref(viewer.current_page)

        for number in range(2, 13):
            viewer.navigate(number)
        gc.collect()
        self.assertIsNotNone(first_page())

        viewer.clear_caches()
        gc.collect()
        self.assertIsNone(first_page())

    def test_page_limit_alone_releases_evicted_page_wrappers(self):
        viewer = self.open_viewer(CacheLimits(pages=1))
        first_page = weakref.ref(viewer.current_page)

        for number in range(2, 13):
            viewer.navigate(number)

        gc.collect()

        self.assertIsNone(first_page())
        self.assertFalse(any(
            isinstance(obj, Page)
            for obj in viewer.doc._resolved_objects.values()
        ))
        self.assertEqual(1, len(viewer._pages))
        viewer.navigate(1)
        self.assertEqual(1, viewer.current_page_number)

    def test_page_limit_preserves_page_tree_mutations_after_invalidation(self):
        viewer = self.open_viewer(CacheLimits(pages=1))
        document = viewer.doc
        root = document.root.Pages
        root["Kids"] = [{
            "Type": "Pages",
            "Count": 1,
            "Kids": [{"Type": "Page", "Marker": "bounded"}],
        }]
        root["Count"] = 1

        document.invalidate_page_tree()

        self.assertEqual("bounded", document.page(1).Marker)
        with self.assertRaises(IndexError):
            document.page(2)


if __name__ == "__main__":
    unittest.main()
