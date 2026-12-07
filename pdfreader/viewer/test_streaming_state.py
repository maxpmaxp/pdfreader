"""Pins what the viewer holds between pages of ``stream_pages``.

The contract (see ``doc/streaming.rst``): after each yielded record the viewer
is on the page just streamed, in the selective extraction mode of the stream,
and ``viewer.stream`` and ``viewer.resources`` equal what a fresh navigation to
that page in that mode builds. The rendered canvas, the canvas cache, the
decoder cache and every page other than the current one are released. The
tests compare the stock iterator, page by page, with a reference iterator that
releases each page with an eager ``clear_caches()``, which is how it behaved
before navigation was deferred.
"""

import gc
import os
import unittest
import weakref
import zlib
from collections import OrderedDict
from io import BytesIO

from pdfreader import ExtractionCategories, SimplePDFViewer
from pdfreader.streaming import StreamingPageIterator
from pdfreader.viewer.simple import SimplePDFViewer as _Simple

from .test_glyph_diagnostics import _pdf, _stream
from .test_streaming import (
    SAMPLES_DIR,
    forms_only_pdf,
    forms_with_malformed_unused_font_pdf,
    malformed_selected_resource_pdf,
    selective_resources_pdf,
)


def multi_page_text_pdf(pages, lines=3, inherited=True, with_form=False):
    """A synthetic text document with fonts inherited from the page tree."""
    objects = OrderedDict()
    objects[1] = b"<< /Type /Catalog /Pages 2 0 R >>"
    kids = b" ".join(
        str(10 + index * 2).encode("ascii") + b" 0 R"
        for index in range(pages)
    )
    resources = b""
    if inherited:
        resources = b" /Resources << /Font << /F1 3 0 R >> >>"
    objects[2] = (
        b"<< /Type /Pages /Kids [" + kids + b"] /Count "
        + str(pages).encode("ascii") + resources + b" >>"
    )
    objects[3] = b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"
    if with_form:
        objects[4] = _stream(
            b"BT /F1 9 Tf (inside form) Tj ET",
            prefix=(
                b"/Type /XObject /Subtype /Form /BBox [0 0 10 10] "
                b"/Resources << /Font << /F1 3 0 R >> >>"
            ),
        )
    for index in range(pages):
        content = b"BT /F1 12 Tf 72 700 Td " + b" ".join(
            "(Page {} line {}) Tj 0 -14 Td".format(index + 1, line).encode(
                "ascii"
            )
            for line in range(lines)
        ) + b" ET"
        if with_form:
            content += b" /Fm Do"
        own = b""
        if not inherited:
            own = b" /Resources << /Font << /F1 3 0 R >> >>"
        if with_form:
            own = (
                b" /Resources << /Font << /F1 3 0 R >> "
                b"/XObject << /Fm 4 0 R >> >>"
            )
        objects[10 + index * 2] = (
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792]" + own
            + b" /Contents " + str(11 + index * 2).encode("ascii")
            + b" 0 R >>"
        )
        objects[11 + index * 2] = _stream(
            zlib.compress(content), b"/Filter /FlateDecode"
        )
    return _pdf(objects)


def pages_without_resources_pdf():
    """No /Resources anywhere: content that uses no resource still works."""
    objects = OrderedDict()
    objects[1] = b"<< /Type /Catalog /Pages 2 0 R >>"
    objects[2] = b"<< /Type /Pages /Kids [3 0 R 5 0 R] /Count 2 >>"
    for page, stream in ((3, 4), (5, 6)):
        objects[page] = (
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 10 10] "
            b"/Contents " + str(stream).encode("ascii") + b" 0 R >>"
        )
        objects[stream] = _stream(b"q 1 0 0 1 0 0 cm Q")
    return _pdf(objects)


def damaged_page_pdf():
    """Page 2 has a malformed /Font entry the text of page 2 selects."""
    return malformed_selected_resource_pdf(
        b"<< /Font 9 >>", b"BT /Bad 10 Tf <00> Tj ET"
    )


class EagerIterator(StreamingPageIterator):
    """Reference: the pre-optimisation release, one eager clear_caches()."""

    def _release_page(self, suppress=False, defer=False):
        if self.viewer is None:
            return
        try:
            self.viewer.clear_caches()
            if ExtractionCategories.DIAGNOSTICS in self.categories:
                self.viewer.glyph_diagnostics.clear()
        except Exception:
            if not suppress:
                raise


def _field_summary(resources, field):
    try:
        return sorted(getattr(resources, field))
    except Exception as error:
        return type(error).__name__


def _resource_summary(resources):
    if resources is None:
        return None
    return (
        dict(
            (field, _field_summary(resources, field))
            for field in resources._fields
        ),
        sorted(resources._font_references),
        sorted(resources._xobject_references),
    )


def snapshot(viewer):
    """Everything observable about the viewer between two pages.

    ``stream`` and ``resources`` are read first so that lazily rebuilt state is
    materialised before the caches are measured.
    """
    stream = viewer.stream
    resources = viewer.resources
    stats = viewer.doc.cache_statistics
    canvas = viewer.canvas
    return {
        "page": viewer.current_page_number,
        "stream": stream,
        "resources": _resource_summary(resources),
        "pages": sorted(viewer._pages),
        "canvas_cache": len(viewer._canvas_cache),
        "decoder_cache": len(viewer._decoder_cache._data)
        if hasattr(viewer._decoder_cache, "_data") else None,
        "canvas": (
            list(canvas.strings), dict(canvas.images), dict(canvas.forms)
        ),
        "gss_depth": len(viewer.gss._stack)
        if hasattr(viewer.gss, "_stack") else None,
        "bracket": list(viewer.bracket_commands_stack),
        "marked": list(viewer._marked_content_stack),
        "resolved": stats["resolved_objects"]["size"],
        "registry": stats["registry_objects"]["size"],
        "intent_active": viewer._extraction_intent is not None,
        "iterator_active": viewer._streaming_iterator is not None,
    }


def run(data, iterator_class, categories, start_page=1, stop_after=None):
    """Drive one iterator, returning records, snapshots and the outcome."""
    viewer = SimplePDFViewer(BytesIO(data))
    iterator = iterator_class(viewer, categories, start_page=start_page)
    records, snapshots, outcome = [], [], None
    try:
        while stop_after is None or len(records) < stop_after:
            try:
                record = next(iterator)
            except StopIteration:
                break
            except Exception as error:
                outcome = type(error).__name__
                break
            records.append(dict(record))
            snapshots.append(snapshot(viewer))
    finally:
        iterator.close()
    after_close = snapshot(viewer) if viewer.stream is not None else None
    viewer.close()
    return records, snapshots, outcome, after_close


class StreamingStateContractTests(unittest.TestCase):

    CATEGORY_SETS = (
        None,
        "text",
        ("text", "images", "forms"),
        "annotations",
        "metadata",
        "diagnostics",
        "full_rendering",
    )

    def assertSameAsEager(self, data, categories, **kwargs):
        expected = run(data, EagerIterator, categories, **kwargs)
        actual = run(data, StreamingPageIterator, categories, **kwargs)
        self.assertEqual(len(expected[0]), len(actual[0]))
        for index, (old, new) in enumerate(zip(expected[0], actual[0])):
            self.assertEqual(
                _comparable(old), _comparable(new),
                "record {} differs".format(index)
            )
        self.assertEqual(expected[1], actual[1])
        self.assertEqual(expected[2], actual[2])
        self.assertEqual(expected[3], actual[3])

    def test_state_between_pages_is_the_fresh_navigation_state(self):
        data = multi_page_text_pdf(4)
        viewer = SimplePDFViewer(BytesIO(data))
        fresh = SimplePDFViewer(BytesIO(data))
        pages = viewer.stream_pages("text")
        for number in range(1, 5):
            record = next(pages)
            self.assertEqual(number, record["page_number"])
            self.assertEqual(number, viewer.current_page_number)
            self.assertEqual([number], sorted(viewer._pages))
            self.assertEqual(0, len(viewer._canvas_cache))
            self.assertEqual([], viewer.canvas.strings)
            self.assertIn(
                "Page {} line 0".format(number).encode("ascii"),
                viewer.stream,
            )
            self.assertEqual(["F1"], sorted(viewer.resources.Font))
            fresh.navigate(number)
            self.assertEqual(fresh.stream, viewer.stream)
        pages.close()
        viewer.close()
        fresh.close()

    def test_close_restores_previous_page_in_ordinary_mode(self):
        data = multi_page_text_pdf(3)
        viewer = SimplePDFViewer(BytesIO(data))
        viewer.navigate(2)
        viewer.render()
        pages = viewer.stream_pages("text", start_page=3)
        next(pages)
        pages.close()
        self.assertIsNone(viewer._extraction_intent)
        self.assertEqual(2, viewer.current_page_number)
        self.assertEqual([2], sorted(viewer._pages))
        self.assertEqual([], viewer.canvas.strings)
        self.assertEqual(0, len(viewer._canvas_cache))
        viewer.render()
        self.assertTrue(viewer.canvas.strings)
        viewer.close()

    def test_clear_caches_rebuilds_the_current_page(self):
        data = multi_page_text_pdf(3)
        viewer = SimplePDFViewer(BytesIO(data))
        viewer.navigate(2)
        viewer.render()
        before = (viewer.stream, _resource_summary(viewer.resources))
        viewer.clear_caches()
        self.assertEqual(2, viewer.current_page_number)
        self.assertEqual([2], sorted(viewer._pages))
        self.assertEqual([], viewer.canvas.strings)
        self.assertEqual(0, len(viewer._canvas_cache))
        self.assertEqual(before[0], viewer.stream)
        self.assertEqual(before[1], _resource_summary(viewer.resources))
        viewer.render()
        self.assertTrue(viewer.canvas.strings)
        viewer.close()

    def test_equivalent_to_eager_release_on_generated_documents(self):
        documents = (
            multi_page_text_pdf(5),
            multi_page_text_pdf(3, inherited=False),
            multi_page_text_pdf(3, with_form=True),
            pages_without_resources_pdf(),
            forms_only_pdf(),
            selective_resources_pdf(),
        )
        for data in documents:
            for categories in self.CATEGORY_SETS:
                with self.subTest(categories=categories, size=len(data)):
                    self.assertSameAsEager(data, categories)

    def test_equivalent_to_eager_release_on_example_pdfs(self):
        for name in sorted(os.listdir(SAMPLES_DIR)):
            if not name.endswith(".pdf") or name.startswith("encrypted"):
                continue
            with open(os.path.join(SAMPLES_DIR, name), "rb") as handle:
                data = handle.read()
            for categories in (
                None, "text", ("images", "forms", "annotations"),
            ):
                with self.subTest(name=name, categories=categories):
                    self.assertSameAsEager(data, categories)

    def test_start_page_and_early_close(self):
        data = multi_page_text_pdf(6)
        self.assertSameAsEager(data, "text", start_page=3)
        self.assertSameAsEager(data, "text", start_page=2, stop_after=2)
        self.assertSameAsEager(data, "text", start_page=7)

    def test_damaged_page_fails_alike(self):
        data = damaged_page_pdf()
        for categories in ("text", "metadata", None):
            with self.subTest(categories=categories):
                self.assertSameAsEager(data, categories)
                self.assertSameAsEager(data, categories, start_page=2)
        self.assertSameAsEager(forms_with_malformed_unused_font_pdf(), "text")
        self.assertSameAsEager(
            forms_with_malformed_unused_font_pdf(), "forms"
        )

    def test_stream_and_resources_can_be_assigned_between_pages(self):
        viewer = SimplePDFViewer(BytesIO(multi_page_text_pdf(2)))
        pages = viewer.stream_pages("text")
        next(pages)
        viewer.stream = b"BT ET"
        self.assertEqual(b"BT ET", viewer.stream)
        self.assertEqual(["F1"], sorted(viewer.resources.Font))
        pages.close()
        viewer.close()

    def test_each_page_is_loaded_once_unless_state_is_read(self):
        viewer = SimplePDFViewer(BytesIO(multi_page_text_pdf(5)))
        loads = []
        original = viewer._load_page_content
        viewer._load_page_content = lambda: (
            loads.append(viewer.current_page_number), original()
        )[1]
        records = list(viewer.stream_pages("text"))
        self.assertEqual(5, len(records))
        # Creating the iterator clears the viewer once, then every page is
        # navigated once; the end of the stream and the restore add two more.
        self.assertEqual([1, 1, 2, 3, 4, 5], loads[:6])
        self.assertLessEqual(len(loads), 8)

    def test_released_page_state_is_not_kept_until_it_is_read(self):
        viewer = SimplePDFViewer(BytesIO(multi_page_text_pdf(3)))
        pages = viewer.stream_pages("text")
        next(pages)
        gc.collect()
        self.assertIsNone(viewer._resources_value)
        self.assertIsNone(viewer._stream_value)
        reference = weakref.ref(viewer.resources)
        next(pages)
        gc.collect()
        self.assertIsNone(reference())
        pages.close()
        viewer.close()

    def test_wrapped_stock_hook_is_not_deferred(self):
        import functools
        calls = []

        class Wrapped(SimplePDFViewer):
            @functools.wraps(SimplePDFViewer.after_navigate)
            def after_navigate(self, number):
                calls.append(number)
                SimplePDFViewer.after_navigate(self, number)

        viewer = Wrapped(BytesIO(multi_page_text_pdf(3)))
        self.assertFalse(viewer._can_defer_content())
        viewer.close()

    def test_subclass_navigation_hook_runs_for_every_release(self):
        calls = []

        class Hooked(SimplePDFViewer):
            def after_navigate(self, number):
                calls.append(number)
                super(Hooked, self).after_navigate(number)

        viewer = Hooked(BytesIO(multi_page_text_pdf(3)))
        del calls[:]
        with viewer.stream_pages("text") as pages:
            for _ in pages:
                pass
        # navigate + eager release per page, then the restore on close.
        self.assertGreaterEqual(len(calls), 6)
        viewer.close()

    def test_navigation_error_closes_iterator_and_restores_viewer(self):
        data = multi_page_text_pdf(3)
        viewer = SimplePDFViewer(BytesIO(data))
        original = _Simple.after_navigate
        calls = []

        def failing(this, number):
            calls.append(number)
            if number == 2:
                raise OSError("boom")
            return original(this, number)

        pages = viewer.stream_pages("text")
        next(pages)
        _Simple.after_navigate = failing
        try:
            with self.assertRaises(OSError):
                next(pages)
        finally:
            _Simple.after_navigate = original
        self.assertTrue(pages.closed)
        self.assertIsNone(viewer._extraction_intent)
        self.assertIsNone(viewer._streaming_iterator)
        viewer.close()


def _comparable(record):
    """Records minus object identity (full_rendering holds a live canvas)."""
    result = {}
    for key, value in record.items():
        if hasattr(value, "strings"):
            result[key] = (
                list(value.strings), sorted(value.images), sorted(value.forms)
            )
        else:
            result[key] = value
    return result


if __name__ == "__main__":
    unittest.main()
