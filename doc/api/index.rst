.. meta::
   :description: pdfreader API reference for PDFDocument, SimplePDFViewer, SimpleCanvas, graphics state, resources, and PDF object types.

API reference
=============

The public API has three layers. Start with the layer that matches your task:

:doc:`document`
  Use :class:`~pdfreader.document.PDFDocument` to inspect PDF structure and raw
  objects. This is the navigation layer used by the viewer.

:doc:`viewer`
  Use :class:`~pdfreader.viewer.SimplePDFViewer` to interpret page operators.
  Each rendered page produces a :class:`~pdfreader.viewer.SimpleCanvas` with
  extracted text, images, forms, and inline images.

:doc:`types`
  Inspect the Python classes that represent catalogs, pages, streams, images,
  forms, inline images, and content operators.

See :doc:`../examples/document_vs_viewer` for a task-based comparison before
working directly with these classes.

.. toctree::
   :maxdepth: 1

   document
   viewer
   types

Top-level imports
-----------------

.. automodule:: pdfreader
   :synopsis: Read PDF structure and extract page content

   .. autodata:: version

   .. data:: PDFDocument

      Alias for :class:`pdfreader.document.PDFDocument`.

   .. data:: SimplePDFViewer

      Alias for :class:`pdfreader.viewer.SimplePDFViewer`.

   .. data:: GlyphInfo

      Alias for :class:`pdfreader.codecs.glyphs.GlyphInfo`.

   .. data:: GlyphDiagnostic

      Alias for :class:`pdfreader.codecs.glyphs.GlyphDiagnostic`.

   .. data:: GlyphDiagnostics

      Alias for :class:`pdfreader.codecs.glyphs.GlyphDiagnostics`.
