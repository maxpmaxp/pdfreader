.. meta::
   :description: Stream selected PDF page extraction records with pdfreader while releasing rendered canvases after each page.
   :og:title: Stream PDF extraction page by page with pdfreader
   :og:description: Select text, images, annotations, forms, metadata, or diagnostics and process one pdfreader page record at a time.
   :og:site_name: pdfreader documentation
   :og:type: article

Stream selected page extraction
===============================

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

The selected category names are explicit extraction intents:

``text``
  ``content``, ``strings``, and ``grouped_strings`` from the page canvas.

``images``
  Safe descriptors for image XObjects and inline images. Encoded bytes are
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

The iterator uses the same interpretation flow as ``SimplePDFViewer.render``.
After each record it clears the rendered canvas, viewer canvas cache, decoder
cache, and resolved page state while keeping the viewer and its input open.
The ordinary ``SimplePDFViewer`` iterator and cache defaults are unchanged.
The record owns all selected plain-data values; a ``full_rendering`` canvas is
owned by that record and must be released by the consumer.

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
