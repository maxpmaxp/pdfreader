.. meta::
   :description: Extract PDF text, images, metadata, and objects in Python with pdfreader. Learn large-file caching, glyph diagnostics, and custom font mappings.
   :google-site-verification: JxOmE0CjwDilnJCbNX5DOrH78HKS6snrAxA1SGvyAzs
   :og:title: pdfreader: extract PDF data in Python
   :og:url: https://pdfreader.readthedocs.io/en/latest/
   :og:description: Parse PDF objects or extract decoded text, images, forms, fonts, and metadata with a read-only Python API that uses no external PDF engine.
   :og:site_name: pdfreader documentation
   :og:type: website

pdfreader |release|: extract PDF data in Python
===============================================

**pdfreader** is a read-only Python library for inspecting PDF files and
extracting text, images, forms, annotations, metadata, and raw objects. It does
not require an external PDF engine. It targets the PDF 1.7 data model and
recognizes PDF 2.0 file headers.
See :doc:`pdf-compatibility` for the supported scope and reporting guidance.

* :class:`~pdfreader.document.PDFDocument` gives low-level access to the
  document catalog, page tree, indirect objects, streams, and metadata.
* :class:`~pdfreader.viewer.SimplePDFViewer` interprets page content and writes
  decoded text, images, forms, and inline images to a
  :class:`~pdfreader.viewer.SimpleCanvas`.

Quick start: extract text in Python
-----------------------------------

.. testsetup::

  import os.path
  sample = os.path.join(samples_dir, 'library-annual-report.pdf')

Install with ``python -m pip install pdfreader``, then render a page and read
its decoded text fragments (the example uses the bundled
:download:`sample PDF <examples/pdfs/library-annual-report.pdf>`):

.. doctest::

  >>> from pdfreader import SimplePDFViewer
  >>> with open(sample, "rb") as stream:
  ...     viewer = SimplePDFViewer(stream)
  ...     viewer.navigate(1)
  ...     viewer.render()
  ...     text = "".join(viewer.canvas.strings)
  ...     page_count = len(list(viewer.doc.pages()))
  >>> text.strip()[:28]
  'Alderbrook Community Library'
  >>> page_count
  12

``viewer.canvas.strings`` holds the text fragments of the rendered page in PDF
content-stream order. The :doc:`tutorial` explains each step, and
:doc:`faq` answers common questions.

When to use pdfreader
---------------------

.. list-table::
   :header-rows: 1
   :widths: 40 60

   * - You need to
     - Use
   * - Read the text, images, forms, or annotations a PDF encodes
     - pdfreader (:doc:`tutorial`)
   * - Inspect raw PDF objects, fonts, CMaps, or the page tree
     - pdfreader (:doc:`examples/navigate_objects`)
   * - Scan large files with a bounded memory footprint
     - pdfreader (:doc:`large-files`)
   * - Text from scanned pages (OCR)
     - An OCR engine; pdfreader can extract the page images first
       (:doc:`faq`)
   * - Visual lines, columns, or tables
     - A layout-aware library (:doc:`comparison`)
   * - Create, edit, merge, split, or rasterize PDFs
     - Another tool; pdfreader is read-only

Common tasks
------------

.. list-table::
   :header-rows: 1
   :widths: 40 60

   * - Task
     - Page
   * - Extract text from a page
     - :doc:`examples/extract_page_text`
   * - Fix missing or garbled characters
     - :doc:`text-extraction`
   * - Save images
     - :doc:`images`
   * - Read interactive form fields (AcroForm)
     - :doc:`forms`
   * - Read text drawn by form XObjects
     - :doc:`examples/extract_form_text`
   * - Read metadata
     - :doc:`metadata`
   * - Read embedded files (attachments)
     - :doc:`attachments`
   * - List digital signatures (not verified)
     - :doc:`signatures`
   * - Open a password-protected PDF
     - :doc:`tutorial`
   * - Process thousands of pages
     - :doc:`large-files` and :doc:`streaming`
   * - Handle a damaged PDF
     - :doc:`malformed-pdfs`
   * - Run from a shell or CI job
     - :doc:`cli`

Choose a starting point
-----------------------

:doc:`installation`
  Install or upgrade pdfreader and check supported Python versions.

:doc:`cli`
  Inspect PDFs from the command line with human-readable or versioned JSON
  reports.

:doc:`tutorial`
  Open a PDF, choose the right interface, and extract content in a few lines.

:doc:`examples/index`
  Follow task-oriented guides for text, images, forms, fonts, CMaps, and raw
  objects.

:doc:`api/index`
  Look up public classes, methods, attributes, and PDF object types.

:doc:`pdf-compatibility`
  Understand PDF 1.7 and PDF 2.0 compatibility boundaries.

:doc:`large-files`
  Use lazy lookups, indexed navigation, and bounded caches for large PDFs.

:doc:`text-extraction`
  Diagnose unmapped font codes, add custom Unicode mappings, and choose a safe
  unknown-glyph policy.

:doc:`images`
  Inspect and save supported PDF images through the page canvas.

:doc:`metadata`
  Read document metadata and distinguish trailer information from XMP streams.

:doc:`forms`
  List the interactive form fields of a PDF with their values, options and
  widget positions.

:doc:`attachments`
  List the embedded files of a PDF, read their metadata and decode them on
  request under a size limit.

:doc:`signatures`
  List digital signatures and check what they claim to cover, without
  verifying them.

:doc:`malformed-pdfs`
  Diagnose parser failures and decide when to preserve, reject, or route a PDF
  to another tool.

:doc:`faq`
  Quick answers: scanned PDFs, reading order, passwords, memory use, and
  garbled text.

:doc:`comparison`
  See where pdfreader fits next to other Python PDF libraries.

:doc:`examples/integration-recipes`
  Copy integration patterns for FastAPI, batch jobs, streams, and OCR fallback.

Capabilities and limits
-----------------------

pdfreader can:

* decode text strings and preserve content-stream text operators;
* extract image XObjects, inline images, image masks, and form XObjects;
* inspect fonts, CMaps, annotations, metadata, and other PDF objects;
* open encrypted or password-protected documents when given the password;
* read objects lazily instead of loading the complete file up front;
* bound retained objects, pages, decoders, CMaps, and canvases; and
* diagnose unresolved font codes or map them with a document-local resolver.

pdfreader does not create, edit, split, merge, or convert PDF files. Extracted
strings follow PDF content-stream order; they are not automatically arranged
into visual lines, columns, or tables. See :doc:`examples/document_vs_viewer`
before choosing an interface.

Get help and contribute
-----------------------

Use the `GitHub issue tracker <https://github.com/maxpmaxp/pdfreader/issues>`_
for bug reports, questions, and feature requests. Contributions may include
code, tests, reviews, bug reports, or documentation improvements. The
`project source <https://github.com/maxpmaxp/pdfreader>`_ is available on
GitHub.

Build this documentation
------------------------

The documentation source is in the ``doc/`` directory. From a source checkout
with the documentation dependencies installed, build the HTML site with::

  python -m sphinx -E -b html doc doc/_build/html

Table of contents
-----------------

.. toctree::
   :maxdepth: 3

   installation
   cli
   tutorial
   text-extraction
   images
   metadata
   forms
   attachments
   signatures
   large-files
   streaming
   persistent-index
   malformed-pdfs
   safety-limits
   faq
   comparison
   pdf-compatibility
   examples/index
   examples/integration-recipes
   api/index
