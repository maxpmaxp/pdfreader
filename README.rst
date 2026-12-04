=========
pdfreader
=========
:Info: See the `pdfreader documentation <https://pdfreader.readthedocs.io/en/latest/>`_.
:Author & Maintainer: Maksym Polshcha <maxp@sterch.net>

**pdfreader** is a read-only Python PDF parser for applications that need the
contents encoded in a PDF, rather than a visual PDF-to-text or document-editing
tool. It parses PDF structure directly and can decode page content into text
fragments, expose images, forms, and annotations, and inspect metadata, fonts,
CMaps, and other PDF objects without an external PDF engine.

Choose pdfreader when you need inspectable, low-level access to PDF content or
predictable memory controls for large documents.

Install
========

Install pdfreader from PyPI::

  pip install pdfreader

Quick start: extract text
=========================

Use ``SimplePDFViewer`` to decode text fragments from every page::

  from pdfreader import SimplePDFViewer

  with open("document.pdf", "rb") as stream:
      viewer = SimplePDFViewer(stream)
      for page_number, canvas in enumerate(viewer, start=1):
          text = "".join(canvas.strings)
          print("Page {}:".format(page_number))
          print(text)
          print()

For the sample PDF ``doc/examples/pdfs/library-annual-report.pdf`` in the source
repository, page 1 starts with ``Alderbrook Community Library`` and the
document has 12 pages. Text rendered inside a form XObject is available in the
nested canvases under ``canvas.forms``.

Use pdfreader or something else?
================================

* Use pdfreader to read text, images, forms, annotations, metadata, or raw
  objects, or to scan large files with bounded memory.
* For scanned pages, extract the page images and use an OCR engine; pdfreader
  does not perform OCR.
* For visual lines, columns, or tables, use a layout-aware library. See the
  `library comparison <https://pdfreader.readthedocs.io/en/latest/comparison.html>`_.
* To create, edit, merge, split, or rasterize PDFs, use another tool.

Command-line reports
====================

Installations also provide a ``pdfreader`` command and the equivalent
``python -m pdfreader`` entry point. They report metadata, page text, image
descriptors, and annotations without printing binary PDF data::

  pdfreader --json document.pdf
  cat document.pdf | python -m pdfreader --pages 1 -

Use ``--output report.json`` for an explicit output path and ``--pages 1,3-5``
to select pages. Exit status ``0`` means a report was written; ``2``, ``3`` and
``4`` signal a usage error, an encrypted PDF and a malformed PDF. See the
`command-line interface guide <https://pdfreader.readthedocs.io/en/latest/cli.html>`_
for the versioned JSON contract, diagnostics, and cache statistics.

For lower-level access, ``PDFDocument`` exposes the document catalog, page
tree, indirect objects, streams, and metadata. For PDFs with missing Unicode
mappings, use the `unknown-glyph diagnostics and custom mapping guide
<https://pdfreader.readthedocs.io/en/latest/text-extraction.html>`_.

What pdfreader provides
=======================

* **Extract PDF text and page content:** decode string fragments, text-showing
  groups, images, form XObjects, annotations, and inline images through
  ``SimpleCanvas``.
* **Inspect PDF structure:** access the document catalog, page tree, indirect
  objects, streams, fonts, CMaps, and metadata with ``PDFDocument``.
* **Process large PDFs:** resolve objects lazily, reuse page and font indexes,
  and opt into bounded caches when memory retention matters.
* **Diagnose custom fonts:** collect unresolved glyph codes, supply a
  document-local glyph resolver, or choose an explicit unknown-glyph policy.
* **Read protected PDFs:** open password-protected documents that use a
  supported PDF standard security handler.
* **Save extracted images:** convert supported PDF image objects to Pillow
  images.

pdfreader does not create, edit, split, merge, rasterize, or convert PDF files.
Extracted text follows content-stream order and does not automatically
reconstruct visual lines, columns, or tables.

PDF version compatibility
=========================

pdfreader targets the PDF 1.7 data model and recognizes standard
``%PDF-2.0`` file headers. Header recognition does not imply complete support
for every feature introduced by ISO 32000-2. See the
`PDF compatibility guide <https://pdfreader.readthedocs.io/en/latest/pdf-compatibility.html>`_
for the tested boundary and reporting guidance.

Python compatibility and large files
====================================

pdfreader is tested on Python 3.6 through Python 3.14. For sequential scans or
long-running services, see the `large-PDF performance and bounded-cache guide
<https://pdfreader.readthedocs.io/en/latest/large-files.html>`_ and the
`page-at-a-time streaming guide
<https://pdfreader.readthedocs.io/en/latest/streaming.html>`_.

Documentation
=============

* `Install or upgrade pdfreader <https://pdfreader.readthedocs.io/en/latest/installation.html>`_
* `Follow the tutorial <https://pdfreader.readthedocs.io/en/latest/tutorial.html>`_
* `Improve text extraction and diagnose unknown glyphs <https://pdfreader.readthedocs.io/en/latest/text-extraction.html>`_
* `Extract images <https://pdfreader.readthedocs.io/en/latest/images.html>`_
* `Read PDF metadata <https://pdfreader.readthedocs.io/en/latest/metadata.html>`_
* `Check PDF version compatibility <https://pdfreader.readthedocs.io/en/latest/pdf-compatibility.html>`_
* `Configure bounded caches for large files <https://pdfreader.readthedocs.io/en/latest/large-files.html>`_
* `Stream pages one at a time <https://pdfreader.readthedocs.io/en/latest/streaming.html>`_
* `Speed up repeated opens with a persistent index <https://pdfreader.readthedocs.io/en/latest/persistent-index.html>`_
* `Use the command line <https://pdfreader.readthedocs.io/en/latest/cli.html>`_
* `Handle malformed PDFs <https://pdfreader.readthedocs.io/en/latest/malformed-pdfs.html>`_
* `Compare Python PDF libraries <https://pdfreader.readthedocs.io/en/latest/comparison.html>`_
* `Use integration recipes <https://pdfreader.readthedocs.io/en/latest/examples/integration-recipes.html>`_
* `Choose PDFDocument or SimplePDFViewer <https://pdfreader.readthedocs.io/en/latest/examples/document_vs_viewer.html>`_
* `Read the FAQ <https://pdfreader.readthedocs.io/en/latest/faq.html>`_
* `Browse task-based examples <https://pdfreader.readthedocs.io/en/latest/examples/index.html>`_
* `Read the API reference <https://pdfreader.readthedocs.io/en/latest/api/index.html>`_

Support and source
==================

Use `GitHub issues <https://github.com/maxpmaxp/pdfreader/issues>`_ for bug
reports, questions, and feature requests. The latest source is available in the
`GitHub repository <https://github.com/maxpmaxp/pdfreader>`_.

References
==========

* `PDF 1.7 specification <https://opensource.adobe.com/dc-acrobat-sdk-docs/standards/pdfstandards/pdf/PDF32000_2008.pdf>`_
* `Adobe CMap and CIDFont specification <https://www.adobe.com/content/dam/acom/en/devnet/font/pdfs/5014.CIDFont_Spec.pdf>`_
* `Adobe CMap resources <https://github.com/adobe-type-tools/cmap-resources>`_
