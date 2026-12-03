.. meta::
   :description: pdfreader Python API reference for PDFDocument, SimplePDFViewer, SimpleCanvas, cache limits, glyph diagnostics, and PDF object types.
   :og:title: Use the pdfreader Python API
   :og:description: Choose PDFDocument, SimplePDFViewer, or the PDF object types reference for the task at hand.
   :og:site_name: pdfreader documentation
   :og:type: article

Use the pdfreader Python API
============================

The public API has three layers. Start with the layer that matches your task:

:doc:`document`
  Use :class:`~pdfreader.document.PDFDocument` to inspect PDF structure and raw
  objects. This is the navigation layer used by the viewer.

:doc:`viewer`
  Use :class:`~pdfreader.viewer.SimplePDFViewer` to interpret page operators.
  Each rendered page produces a :class:`~pdfreader.viewer.SimpleCanvas` with
  extracted text, images, forms, and inline images.

:doc:`../streaming`
  Use ``SimplePDFViewer.stream_pages`` for selected, page-at-a-time records
  with bounded transient canvas state.

:doc:`types`
  Inspect the Python classes that represent catalogs, pages, streams, images,
  forms, inline images, and content operators.

:doc:`exceptions`
  Catch broad PDF failures or focused parser, filter, encryption, navigation,
  resource, and extraction categories.

See :doc:`../examples/document_vs_viewer` for a task-based comparison before
working directly with these classes. Use :doc:`../large-files` for cache
tuning or :doc:`../text-extraction` for unresolved font codes.

.. toctree::
   :maxdepth: 1

   document
   viewer
   types
   exceptions

Top-level imports
-----------------

.. automodule:: pdfreader
   :synopsis: Read PDF structure and extract page content

   .. autodata:: version

   .. data:: PDFDocument

      Alias for :class:`pdfreader.document.PDFDocument`.

   .. data:: SimplePDFViewer

      Alias for :class:`pdfreader.viewer.SimplePDFViewer`.

``GlyphInfo``, ``GlyphDiagnostic``, ``GlyphDiagnostics``, and
``UnknownGlyphError`` are top-level aliases for the custom glyph-resolution
API documented in :doc:`viewer`.

The public exception hierarchy is also available from the top-level package;
see :doc:`exceptions` for compatibility details and safe troubleshooting
context.
