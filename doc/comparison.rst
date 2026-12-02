.. meta::
   :description: Compare pdfreader, pypdf, pdfplumber, and PyMuPDF for PDF parsing, extraction, layout analysis, rendering, and document editing.
   :og:title: Choose a Python PDF library: pdfreader, pypdf, pdfplumber, or PyMuPDF
   :og:description: A capability-focused comparison with honest limitations and selection guidance for common PDF engineering use cases.
   :og:site_name: pdfreader documentation
   :og:type: article

Choose a Python PDF library
===========================

pdfreader, `pypdf <https://pypdf.readthedocs.io/en/latest/>`_,
`pdfplumber <https://github.com/jsvine/pdfplumber>`_, and
`PyMuPDF <https://pymupdf.readthedocs.io/en/latest/>`_ solve overlapping but
different problems. The right choice depends on whether the application needs
PDF-native objects, layout analysis, page rendering, or document mutation.

This is a capability guide, not a benchmark. It makes no general speed or
memory ranking: PDF producers, file size, content streams, and the extraction
operation all affect results.

At a glance
-----------

.. list-table::
   :header-rows: 1
   :widths: 18 27 27 28

   * - Library
     - Strengths
     - Limitations and trade-offs
     - A good fit when
   * - ``pdfreader``
     - Read-only access to PDF structure, indirect objects, streams, page
       resources, metadata, images, and content-stream text. Lazy lookup and
       opt-in bounded caches are part of the API.
     - Text is exposed in content-stream order; it does not reconstruct
       paragraphs, columns, or tables. It does not edit, render complete
       pages, or perform OCR.
     - You need a small, inspectable parser boundary and want to reason about
       the PDF objects an extraction result came from.
   * - ``pypdf``
     - General-purpose PDF reader and writer with page operations, metadata,
       forms, merging, and text extraction, including a layout-oriented text
       mode in its current documentation.
     - Text extraction still depends on how the source PDF encodes text and
       is not OCR. Image and cryptography features may require its optional
       extras; review its current installation guidance.
     - You need to read and write PDFs, merge or split pages, or update PDF
       metadata in Python.
   * - ``pdfplumber``
     - Detailed character, line, rectangle, curve, and image metadata;
       coordinate-aware text extraction, table extraction, and visual
       debugging. It is built on ``pdfminer.six``.
     - It works best on machine-generated PDFs, and its image objects do not
       directly reconstruct image content. It is not an OCR, generation, or
       PDF-modification tool.
     - You need to inspect page geometry or extract tables from a
       machine-generated document.
   * - ``PyMuPDF``
     - A broad binding to MuPDF for PDF and other document formats, including
       text extraction, page rendering, image work, annotations, and document
       manipulation. Its documentation also describes OCR integrations.
     - It has a native engine and its licensing and distribution terms need to
       be reviewed for the application. Its object model is different from
       pdfreader's low-level Python PDF objects.
     - You need a rendering-capable, broad document toolkit and accept its
       native-runtime and licensing considerations.

Use-case guidance
-----------------

Inspect PDF objects and streams
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Choose ``pdfreader`` when the application needs the catalog, page tree,
indirect references, raw or filtered streams, resource dictionaries, or
document-local glyph diagnostics. Start with
:class:`~pdfreader.document.PDFDocument`; use
:class:`~pdfreader.viewer.SimplePDFViewer` when page content operators must be
interpreted. The result is deliberately close to the PDF structure rather
than a reconstructed visual document.

Extract text for an application
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Use ``pdfreader`` when content-stream order and explicit PDF-level control are
useful, or when unresolved glyphs need structured diagnostics and a
document-local resolver. Use ``pdfplumber`` when character positions, layout
objects, search coordinates, or tables are central. Use ``pypdf`` or
``PyMuPDF`` when their higher-level text APIs fit the application and the
application does not need pdfreader's object model. None of these choices
removes the need to test representative PDFs; scanned pages may need OCR.

Extract images or render pages
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

``pdfreader`` exposes image XObjects and inline images and can convert
supported image objects to Pillow images, but it does not render a complete
page. ``pdfplumber`` exposes image positions and attributes but documents no
direct reconstruction of image content. ``PyMuPDF`` is the natural candidate
when page rasterization or a broader rendering toolkit is a requirement. With
``pypdf``, check the current image-extraction and optional-dependency guidance
for the image formats in the input corpus.

Modify, merge, or write PDFs
~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Do not choose ``pdfreader`` for document mutation: its API is read-only. Start
with ``pypdf`` for Python PDF reading and writing, page merging, or metadata
updates. Consider ``PyMuPDF`` when mutation must be combined with rendering or
other MuPDF capabilities. ``pdfplumber`` is focused on inspection and
extraction, not generation or modification.

Handle malformed or untrusted input
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

``pdfreader`` can perform limited best-effort object lookup when an index is
incomplete, but it is not a PDF repair or sanitization tool. A successful parse
still needs application-level verification. Compare the parser behavior and
error handling of the candidate libraries against the actual input corpus;
avoid inferring a general damaged-file guarantee from a single fixture.

Dependencies and deployment
----------------------------

The current pdfreader package uses no separate PDF engine. Its normal runtime
dependencies include Pillow for the image adapter, PyCryptodome for supported
encryption handling, and the other packages declared by the release. There is
no optional ``pdfreader`` engine extra required for the APIs described here.

The other projects have different deployment choices. ``pypdf`` documents
optional extras for some cryptography and image tasks. ``pdfplumber`` brings
the ``pdfminer.six`` parsing stack. PyMuPDF bundles or loads the MuPDF engine,
so review its current installation, licensing, and redistribution terms before
shipping it.

Read the current project documentation before pinning a dependency:

* `pypdf installation and optional dependencies <https://pypdf.readthedocs.io/en/latest/user/installation.html>`_
* `pypdf text extraction <https://pypdf.readthedocs.io/en/latest/user/extract-text.html>`_
* `pdfplumber capabilities and limitations <https://github.com/jsvine/pdfplumber#comparison-to-other-libraries>`_
* `PyMuPDF feature comparison <https://pymupdf.readthedocs.io/en/latest/about.html>`_
* `PyMuPDF image extraction and rendering <https://pymupdf.readthedocs.io/en/latest/recipes-images.html>`_

For pdfreader-specific examples, continue with :doc:`text-extraction`,
:doc:`images`, :doc:`metadata`, :doc:`large-files`, or
:doc:`malformed-pdfs`.
