"""Opt-in, page-at-a-time extraction records.

The streaming iterator sits at the boundary of the existing
``SimplePDFViewer`` interpretation flow. It turns the resulting canvas into a
selected, plain-data record, installs a matching internal extraction intent,
and releases the viewer caches before returning the next page.
"""

import logging
import weakref
from collections import OrderedDict

from .intent import ExtractionIntent

log = logging.getLogger(__name__)


class ExtractionCategories(object):
    """Names accepted by :meth:`SimplePDFViewer.stream_pages`.

    These names are also mapped to the internal extraction intents used for
    selective resource resolution.
    """

    TEXT = "text"
    IMAGES = "images"
    ANNOTATIONS = "annotations"
    FORMS = "forms"
    DIAGNOSTICS = "diagnostics"
    METADATA = "metadata"
    FULL_RENDERING = "full_rendering"

    ALL = (
        TEXT,
        IMAGES,
        ANNOTATIONS,
        FORMS,
        DIAGNOSTICS,
        METADATA,
        FULL_RENDERING,
    )

    @classmethod
    def normalize(cls, categories):
        """Return unique category names in caller-specified order."""
        if categories is None:
            categories = (cls.TEXT,)
        elif isinstance(categories, str):
            categories = (categories,)
        else:
            try:
                categories = tuple(categories)
            except TypeError:
                raise TypeError(
                    "categories must be a string or an iterable of strings"
                )

        result = []
        for category in categories:
            if not isinstance(category, str):
                raise TypeError("extraction category names must be strings")
            if category not in cls.ALL:
                raise ValueError(
                    "unknown extraction category {!r}; choose from {}".format(
                        category, ", ".join(cls.ALL)
                    )
                )
            if category not in result:
                result.append(category)
        return tuple(result)


class StreamingPage(dict):
    """A JSON-friendly page record returned by ``stream_pages``.

    The mapping contains ``page_number`` and ``categories`` in addition to
    the selected category fields. ``full_rendering`` is intentionally the
    exception to the JSON-friendly rule: its value is an owned
    ``SimpleCanvas`` snapshot for callers that explicitly request it.
    """

    def __init__(self, page_number, categories, values):
        self.page_number = page_number
        self.categories = tuple(categories)
        data = OrderedDict(
            (
                ("page_number", page_number),
                ("categories", self.categories),
            )
        )
        data.update(values)
        super(StreamingPage, self).__init__(data)

    def as_dict(self):
        """Return a shallow plain-dict view of this record."""
        return dict(self)


def _cli_serializers():
    """Load the CLI's established safe PDF summaries without a cycle."""
    from .cli import (
        _annotation_summary,
        _canvas_summary,
        _diagnostic_summary,
        _image_summary,
        _safe_pdf_value,
    )
    return (
        _annotation_summary,
        _canvas_summary,
        _diagnostic_summary,
        _image_summary,
        _safe_pdf_value,
    )


def _record_for(viewer, categories):
    (
        annotation_summary,
        canvas_summary,
        diagnostic_summary,
        image_summary,
        safe_value,
    ) = _cli_serializers()
    canvas = viewer.canvas
    values = {}

    if ExtractionCategories.TEXT in categories:
        values[ExtractionCategories.TEXT] = {
            "content": canvas.text_content,
            "strings": list(canvas.strings),
            "grouped_strings": list(canvas.grouped_strings),
        }

    if ExtractionCategories.IMAGES in categories:
        values[ExtractionCategories.IMAGES] = {
            "xobjects": [
                image_summary(image, "xobject", name=name)
                for name, image in sorted(
                    canvas.images.items(), key=lambda item: str(item[0])
                )
            ],
            "inline": [
                image_summary(image, "inline", index=index)
                for index, image in enumerate(canvas.inline_images)
            ],
        }

    if ExtractionCategories.ANNOTATIONS in categories:
        values[ExtractionCategories.ANNOTATIONS] = (
            None
            if canvas.annotations is None
            else [
                annotation_summary(annotation)
                for annotation in canvas.annotations
            ]
        )

    if ExtractionCategories.FORMS in categories:
        values[ExtractionCategories.FORMS] = canvas_summary(canvas)["forms"]

    if ExtractionCategories.DIAGNOSTICS in categories:
        values[ExtractionCategories.DIAGNOSTICS] = [
            diagnostic_summary(item) for item in viewer.glyph_diagnostics
        ]

    if ExtractionCategories.METADATA in categories:
        values[ExtractionCategories.METADATA] = safe_value(viewer.metadata)

    if ExtractionCategories.FULL_RENDERING in categories:
        values[ExtractionCategories.FULL_RENDERING] = canvas.copy()

    return StreamingPage(viewer.current_page_number, categories, values)


def _active_iterator(viewer):
    """Return the viewer's live streaming iterator, or ``None``."""
    reference = getattr(viewer, "_streaming_iterator", None)
    return None if reference is None else reference()


class StreamingPageIterator(object):
    """Explicitly closable iterator over selected page extraction records."""

    def __init__(self, viewer, categories, start_page=1):
        if isinstance(start_page, bool) or not isinstance(start_page, int):
            raise TypeError("start_page must be a positive integer")
        if start_page < 1:
            raise ValueError("start_page must be a positive integer")
        active_iterator = _active_iterator(viewer)
        if active_iterator is not None and not active_iterator.closed:
            raise RuntimeError(
                "only one active streaming iterator is supported per viewer"
            )
        self.viewer = viewer
        self.categories = ExtractionCategories.normalize(categories)
        self._extraction_intent = ExtractionIntent.from_categories(
            self.categories
        )
        self.next_page = start_page
        self.closed = False
        self._diagnostics_was_enabled = None
        self._previous_extraction_intent = getattr(
            self.viewer, "_extraction_intent", None
        )
        self._previous_page_number = getattr(
            self.viewer, "current_page_number", None
        )
        # The viewer only holds a weak reference: an iterator that its
        # caller dropped without closing is finalized (see __del__) instead
        # of keeping the viewer in streaming mode for good.
        self.viewer._streaming_iterator = weakref.ref(self)
        try:
            self.viewer._extraction_intent = self._extraction_intent
            # A caller may have rendered pages through the ordinary viewer
            # first. Streaming must re-interpret each page so its selected
            # categories, especially diagnostics, cannot be satisfied by a
            # stale full canvas.
            self.viewer.clear_caches()
            self.viewer._canvas_cache.clear()
            self.viewer._decoder_cache.clear()
            if ExtractionCategories.DIAGNOSTICS in self.categories:
                self._diagnostics_was_enabled = (
                    self.viewer.glyph_diagnostics.enabled
                )
                self.viewer.glyph_diagnostics.enabled = True
                self.viewer.glyph_diagnostics.clear()
        except BaseException:
            self.viewer._extraction_intent = self._previous_extraction_intent
            self._unregister()
            raise

    def __del__(self):
        # An abandoned iterator (``break`` out of a ``for`` loop, an early
        # return, ``islice``) must not leave the viewer in extraction mode.
        try:
            if not getattr(self, "closed", True):
                self.close()
        except Exception:
            try:
                log.debug("Streaming cleanup failed while finalizing",
                          exc_info=True)
            except Exception:
                pass

    def _unregister(self):
        """Forget this iterator on the viewer (also when it is already dead)."""
        reference = getattr(self.viewer, "_streaming_iterator", None)
        if reference is not None and reference() in (None, self):
            self.viewer._streaming_iterator = None

    def __iter__(self):
        return self

    def __enter__(self):
        return self

    def __exit__(self, type, value, traceback):
        if type is None:
            self.close()
            return
        try:
            self.close()
        except Exception:
            log.debug("Streaming cleanup failed while handling an exception",
                      exc_info=True)

    def __next__(self):
        if self.closed:
            raise StopIteration()

        number = self.next_page
        try:
            self.viewer.navigate(number)
        except BaseException as error:
            from .viewer.pdfviewer import PageDoesNotExist

            if isinstance(error, PageDoesNotExist):
                self.closed = True
                try:
                    self._release_page(suppress=True)
                finally:
                    self._restore_diagnostics(suppress=True)
                raise StopIteration()
            self.closed = True
            try:
                self._release_page(suppress=True)
            finally:
                self._restore_diagnostics(suppress=True)
            raise

        # Keep only the page currently being interpreted. The ordinary
        # viewer retains all pages for backwards compatibility.
        current_page = self.viewer.current_page
        self.viewer._pages.clear()
        self.viewer._pages[number] = current_page

        try:
            if self._extraction_intent.needs_content:
                self.viewer.render()
            record = _record_for(self.viewer, self.categories)
        except BaseException:
            self.closed = True
            try:
                self._release_page(suppress=True)
            finally:
                self._restore_diagnostics(suppress=True)
            raise

        try:
            self._release_page(defer=True)
        except BaseException:
            self.closed = True
            try:
                self._release_page(suppress=True)
            finally:
                self._restore_diagnostics(suppress=True)
            raise

        self.next_page += 1
        return record

    def close(self):
        """Stop iteration and release the current page's transient state.

        Closing the iterator never closes the caller-owned viewer or input
        stream. Page interpretation errors are propagated by ``next`` and
        transient state is still released before the error reaches the caller.
        """
        if not self.closed:
            self.closed = True
            try:
                self._release_page()
            finally:
                self._restore_diagnostics(suppress=True)

    def _restore_diagnostics(self, suppress=False):
        if self._diagnostics_was_enabled is not None:
            self.viewer.glyph_diagnostics.enabled = (
                self._diagnostics_was_enabled
            )
            self._diagnostics_was_enabled = None
        if getattr(self.viewer, "_extraction_intent", None) \
                is self._extraction_intent:
            self.viewer._extraction_intent = self._previous_extraction_intent
            try:
                if (
                    self._previous_page_number is not None
                    and self.viewer.current_page_number
                    != self._previous_page_number
                ):
                    self.viewer._pages.clear()
                    self.viewer.navigate(self._previous_page_number)
                else:
                    self.viewer.clear_caches()
            except Exception:
                # Do not leave selective interpretation active after cleanup
                # fails. The caller receives the restoration error.
                self.viewer._extraction_intent = self._previous_extraction_intent
                # The selective stream/resources no longer describe the
                # restored mode; make a later render() fail instead of
                # silently producing partial content. navigate() recovers.
                self.viewer.stream = None
                self._unregister()
                if not suppress:
                    raise
                # Best effort: never replace StopIteration, close() or an
                # original error. render() now fails until navigate().
                log.warning(
                    "Could not restore the viewer after streaming; call "
                    "navigate() before rendering again.",
                    exc_info=True,
                )
        self._unregister()

    def _release_page(self, suppress=False, defer=False):
        if self.viewer is None:
            return
        try:
            self.viewer._clear_caches(defer_content=defer)
            if ExtractionCategories.DIAGNOSTICS in self.categories:
                self.viewer.glyph_diagnostics.clear()
        except Exception:
            if not suppress:
                raise


__all__ = (
    "ExtractionCategories",
    "StreamingPage",
    "StreamingPageIterator",
)
