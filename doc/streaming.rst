.. meta::
   :description: Stream selected PDF page extraction records with pdfreader while releasing rendered canvases after each page.
   :og:title: Stream PDF extraction page by page with pdfreader
   :og:description: Select text, images, annotations, forms, metadata, or diagnostics and process one pdfreader page record at a time.
   :og:site_name: pdfreader documentation
   :og:type: article

Stream selected page extraction
===============================

``SimplePDFViewer.stream_pages`` yields one plain-data record per page and
releases that page's canvas, decoders and resolved objects before moving on, so
the retained page state does not grow with page count (the cross-reference
lookup index is kept, and it grows with the number of objects in the file).
Use :meth:`~pdfreader.viewer.SimplePDFViewer.stream_pages` when a sequential
consumer should process one page at a time instead of retaining the complete
set of rendered canvases. The default record contains text summaries and is a
plain mapping that can be serialized as JSON::

  import json
  from pdfreader import SimplePDFViewer

  with open("document.pdf", "rb") as stream:
      viewer = SimplePDFViewer(stream)
      pages = viewer.stream_pages(categories=("text", "annotations"))
      try:
          for page in pages:
              print(page["page_number"], page["text"]["content"])
              print(json.dumps(page))
      finally:
          pages.close()

A runnable example on a bundled sample, using the iterator as a context
manager:

.. testsetup::

   import json
   import os.path
   from pdfreader import SimplePDFViewer
   file_name = os.path.join(samples_dir, "annotated-garden-notice.pdf")

.. doctest::

   >>> with open(file_name, "rb") as stream:
   ...     viewer = SimplePDFViewer(stream)
   ...     with viewer.stream_pages(categories=("text", "annotations")) as pages:
   ...         for page in pages:
   ...             print(page["page_number"], page["text"]["strings"][:3],
   ...                   len(page["annotations"]))
   ...             print(sorted(page))
   ...             print(isinstance(json.dumps(page), str))
   1 ['Re', 'a', 'dy'] 3
   ['annotations', 'categories', 'page_number', 'text']
   True

The selected category names are explicit extraction intents:

``text`` (the default)
  ``content`` (``canvas.text_content``), ``strings``, and ``grouped_strings`` from the page canvas.

``images``
  A mapping with ``xobjects`` and ``inline`` lists of safe descriptors for
  image XObjects and inline images (the same entries as the ``images`` and
  ``inline_images`` lists of the :doc:`cli` JSON report). Encoded bytes are
  represented by length and SHA-256 rather than retained in the record.

``annotations``
  Safe annotation summaries, or ``None`` when the page has no annotations.

``forms``
  JSON-friendly nested Form XObject summaries, including their interpreted
  text and nested forms.

``diagnostics``
  JSON-friendly unresolved-glyph diagnostics for the current page. Diagnostics
  are collected automatically for this mode and cleared after each page, so a
  stream does not accumulate an unbounded document-wide diagnostic list. The
  viewer's previous diagnostics setting is restored when the stream closes.

``metadata``
  The safe document metadata summary. It is repeated on each record so a
  consumer can handle each record independently.

``full_rendering``
  An owned :class:`~pdfreader.viewer.SimpleCanvas` copy under the
  ``full_rendering`` key. This is the opt-in compatibility escape hatch for
  consumers that need the complete canvas and is not JSON serializable.

Every record also has ``page_number`` and ``categories`` (the selected names,
without duplicates, in the order given). ``categories`` accepts one name or an
iterable of names; an unknown name raises ``ValueError``. Records are
:class:`~pdfreader.streaming.StreamingPage` dictionaries (``as_dict()`` returns
a plain ``dict``), the iterator is a
:class:`~pdfreader.streaming.StreamingPageIterator`, and
:class:`~pdfreader.streaming.ExtractionCategories` lists the names. A
``start_page`` below 1 raises ``ValueError`` and a non-integer one ``TypeError``.
Iteration ends after the last page.

The iterator uses the same interpretation flow as ``SimplePDFViewer.render``.
After each record it clears the rendered canvas, viewer canvas cache, decoder
cache, and resolved page state while keeping the viewer and its input open.
The ordinary ``SimplePDFViewer`` iterator and cache defaults are unchanged.
The record owns all selected plain-data values; a ``full_rendering`` canvas is
owned by that record and must be released by the consumer.

Limits and behavior to know
---------------------------

* **One active iterator per viewer.** Creating a second
  ``stream_pages`` iterator while the first is open raises ``RuntimeError``,
  because both would drive the same page position, caches, and extraction
  mode. Close the first (or finish it) before starting another, or open a
  second viewer. An iterator nobody refers to any more does not count: it is
  closed when it is garbage collected (see below). Iterators and viewers are not thread-safe; see
  :doc:`large-files`.
* **The viewer's caches are cleared, on purpose.** Creating the iterator
  clears the viewer's canvas cache, decoder cache, and cached page state, and
  each record release and ``close()`` clear them again. Cached full canvases
  and decoders were built for a different extraction mode and could satisfy a
  selective request with stale data, and keeping or restoring them would hold
  the very memory streaming exists to release. After ``close()`` the viewer is
  back on the page it showed before the stream (re-navigated, so its canvas is
  empty until you call ``render()``) in its ordinary mode. Do not interleave
  ``navigate``, ``render``, or reads of ``viewer.canvas`` with an active
  iterator and expect earlier results; the iterator drives the viewer. To keep
  an ordinary viewer's caches warm while streaming, use a second viewer on
  another file object for the stream.
* **What the viewer holds between records.** After each record the viewer
  is parked on the page it just streamed, in the extraction mode of the
  stream (so ``viewer.current_page_number`` is that page and
  ``viewer.extraction_intent`` follows the selected categories). Reading
  ``viewer.stream`` and ``viewer.resources`` returns what a fresh
  ``navigate()`` to that page builds in that mode: the decoded content bytes
  (empty when no selected category needs content) and a resource view that
  holds no resolved objects from the page just interpreted. The canvas is
  empty, the graphics state is new, and the canvas cache, the decoder cache,
  the resolved-object caches and every other page are cleared; only the
  current page wrapper stays. This is the same state ``viewer.clear_caches()``
  leaves on an ordinary viewer, and ``close()`` ends in it too, after
  restoring the previous page and mode. To avoid navigating each page twice,
  the iterator rebuilds ``stream`` and ``resources`` of the released page on
  first read, and not at all when the next record's navigation replaces them
  first; the values are the same either way. A viewer subclass that overrides
  ``after_navigate`` gets the eager rebuild, so its hook runs at every
  release.
* **Cancellation is cooperative, between pages only.** Stop by calling
  ``close()`` or leaving the ``with`` block. ``break``-ing out of a ``for``
  loop does not close the iterator by itself: the iterator stays open, and
  keeps the viewer in streaming mode, for as long as something refers to it.
  Once the last reference is dropped (the loop was over a temporary, the
  variable went out of scope, or an early ``return`` left the function) the
  iterator closes itself when it is garbage collected, which CPython does
  at once, and the viewer is restored as ``close()`` would. Do not rely on
  that on other implementations: use ``with`` or ``close()``. The page being
  interpreted is never interrupted, and there is no
  timeout. There is deliberately no ``should_stop`` or ``on_page`` callback,
  event, or visitor API: the loop body already runs between pages and can stop
  at any time, so a callback would add a second way to do the same thing, and
  interrupting a page in mid-interpretation would need hooks inside the
  content-stream interpreter that stream_pages is not meant to change. Bound
  the cost of a hostile page with the usual process-level controls (a worker
  process with a timeout) instead.
* **It is sequential.** Records come in page order starting at ``start_page``
  (default 1); there is no parallel mode.
* **Records are independent.** Records you already received stay valid after
  an error or after ``close()``.

Verify the single-iterator rule and early stop:

.. doctest::

   >>> with open(os.path.join(samples_dir, "library-annual-report.pdf"), "rb") as stream:
   ...     viewer = SimplePDFViewer(stream)
   ...     first = viewer.stream_pages(categories="text")
   ...     try:
   ...         viewer.stream_pages()
   ...     except RuntimeError as error:
   ...         print(error)
   ...     print(next(first)["page_number"])
   ...     first.close()
   ...     print(first.closed, list(first))
   only one active streaming iterator is supported per viewer
   1
   True []
   >>> with open(os.path.join(samples_dir, "library-annual-report.pdf"), "rb") as stream:
   ...     viewer = SimplePDFViewer(stream)
   ...     print([page["page_number"] for page in viewer.stream_pages(start_page=11)])
   [11, 12]

Closing and errors
------------------

Call ``close()`` when stopping early, or use the iterator as a context manager.
Page navigation and interpretation exceptions are propagated unchanged after
transient state is cleaned up. Closing the iterator does not close the viewer
or its caller-owned stream. If a page fails, previously yielded records remain
valid and the viewer can be closed or reused explicitly.

Selective resource resolution
-----------------------------

The selected categories also guide the page interpreter. Text and diagnostic
records resolve only the fonts, properties, and form dependencies they need;
image records resolve referenced image XObjects; annotation- and metadata-only
records skip page-content interpretation. Inherited resources and nested forms
retain their required dependencies. ``full_rendering`` keeps the complete
historical interpretation path for callers that need the full canvas.
