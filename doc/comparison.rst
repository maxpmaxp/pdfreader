.. meta::
   :description: Which Python PDF library should you use? Compare pdfreader, pypdf, pdfplumber, PyMuPDF, pdfminer.six and pikepdf by task, license and limits.
   :og:title: Choose a Python PDF library: pdfreader, pypdf, pdfplumber, PyMuPDF
   :og:description: A decision guide with a feature table, task scenarios and honest limits for pdfreader and five other Python PDF libraries.
   :og:site_name: pdfreader documentation
   :og:type: article

.. testsetup::

  import os.path
  sample = os.path.join(samples_dir, 'library-annual-report.pdf')

Choose a Python PDF library
===========================

Python has several widely used PDF libraries. They overlap, but each is built
for a different job: reading PDF structure, extracting text with layout,
rendering pages, or editing files. This page helps you pick one for your task
and says where pdfreader is the wrong choice.

*Last verified: 2026-12-04, against pypdf 7.2.0, pdfplumber 0.11.10,
PyMuPDF 1.28.2, pdfminer.six 20260107 and pikepdf 10.13.0, and this source tree
of pdfreader (0.4.0.dev0). Newer releases of some of these exist (PyMuPDF has
since reached 2.x, pikepdf 10.18 and pdfplumber 0.11.11), and their
requirements differ in places, for example PyMuPDF 2.x and pikepdf 10.18 need
Python 3.11 or newer.* These projects change; check their current
documentation before you commit to one.
This is a capability guide, not a benchmark: it contains no speed or memory
numbers, because results depend on the file, the producer and the operation.

Which library should I use?
---------------------------

* **Edit, merge, split, encrypt or fill PDFs:** ``pypdf`` (pure Python), or
  ``pikepdf`` for structural repair and lossless rewriting, or ``PyMuPDF``.
  Not pdfreader, which is read-only.
* **Render pages to images:** ``PyMuPDF`` (or ``pypdfium2``, which
  ``pdfplumber`` itself uses for page images). Not pdfreader.
* **Text in visual reading order, character coordinates or tables:**
  ``pdfplumber``, ``pdfminer.six`` or ``PyMuPDF``. ``pypdf`` has a
  layout-oriented text mode but no table extraction.
* **Quick text from ordinary PDFs inside a larger editing workflow:**
  ``pypdf`` or ``PyMuPDF``.
* **Read-only access to raw PDF objects, streams, fonts and content-stream
  text, with explicit diagnostics for characters that cannot be mapped to
  Unicode, from code written in pure Python:** ``pdfreader``.
* **Scanned pages with no text layer:** every library here needs an OCR
  engine in addition; see :doc:`images`.

How do the libraries compare?
-----------------------------

.. list-table::
   :header-rows: 1
   :widths: 16 14 14 14 14 14 14

   * - Capability
     - pdfreader
     - pypdf
     - pdfplumber
     - pdfminer.six
     - PyMuPDF
     - pikepdf
   * - License
     - MIT
     - BSD-3-Clause
     - MIT
     - MIT
     - AGPL-3.0 or commercial (Artifex)
     - MPL-2.0
   * - Implementation
     - Pure-Python code; installs binary wheels for ``bitarray``, ``pillow``
       and ``pycryptodome``
     - Pure-Python code (``cryptography`` is needed only for AES, via the
       ``crypto`` extra)
     - Pure-Python code; depends on ``pdfminer.six`` and, for page images,
       ``pypdfium2`` (native)
     - Pure-Python code
     - Native MuPDF (binary wheels)
     - Native qpdf (binary wheels)
   * - Python versions
     - 3.6 to 3.14 tested
     - 3.10 and newer
     - 3.8 and newer
     - 3.10 and newer
     - 3.10 and newer (1.28.2); 3.11 and newer (2.x)
     - 3.10 and newer (10.13.0); 3.11 and newer (10.18)
   * - Read-only?
     - Yes
     - No
     - Yes
     - Yes
     - No
     - No
   * - Text extraction
     - Content-stream order, no layout
     - Plain and layout-oriented modes
     - Layout-aware, with coordinates
     - Layout analysis
     - Plain, blocks, words, HTML, JSON
     - Not its purpose
   * - Tables
     - No
     - No
     - Yes
     - No
     - Yes (``find_tables``)
     - No
   * - Render pages to images
     - No
     - No
     - Yes, through ``pypdfium2``
     - No
     - Yes
     - No
   * - Extract embedded images
     - Yes (Pillow conversion has limits)
     - Yes (needs Pillow)
     - Positions and attributes
     - Yes (optional extra)
     - Yes
     - Yes
   * - Edit, merge, split
     - No
     - Yes
     - No
     - No
     - Yes
     - Yes
   * - AcroForm fields
     - Read-only field API
     - Read and write
     - Not its purpose
     - Not its purpose
     - Read and write
     - Low-level objects
   * - Encrypted files
     - RC4 and AES, revisions 2 to 6; password through the API or the command-line options
     - RC4 built in; AES needs the ``crypto`` extra
     - Through ``pdfminer.six``
     - Yes
     - Yes
     - Yes
   * - Raw object and stream access
     - Central feature
     - Yes, low-level API
     - Limited
     - Limited
     - Yes, low-level API
     - Central feature
   * - Other formats
     - PDF only
     - PDF only
     - PDF only
     - PDF only
     - XPS, EPUB, images and more
     - PDF only

Notes on the table: ``Yes`` means a documented feature, not a quality
guarantee; test on your own files. ``pypdfium2`` is a separate library
(BSD-3-Clause or Apache-2.0) that ``pdfplumber`` pulls in. Python versions are
the ``Requires-Python`` values of the releases named above (plus the newer
releases noted in the table); older releases of each library supported older
Pythons. PyMuPDF's OCR support calls the external
Tesseract engine rather than bundling it.

Which one fits my scenario?
---------------------------

Extract text from invoices or reports
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

If the PDF has a text layer, any of these can work. Start with ``pdfplumber``
when the values sit in table cells or in columns, since it gives character
positions and table detection. Use ``pypdf`` or ``PyMuPDF`` for plain text.
``pdfreader`` returns text in content-stream order, the order the producer
wrote it. For many generated invoices that is also reading order, but
multi-column pages and tables can interleave. See :doc:`text-extraction`,
:doc:`examples/task-recipes` and :doc:`examples/extract_page_text`.

Fill or edit form fields
~~~~~~~~~~~~~~~~~~~~~~~~

Use ``pypdf`` or ``PyMuPDF`` to fill, flatten or edit them. pdfreader reads the
interactive AcroForm fields (names, types, values, options, flags and widget
positions, :doc:`forms`) and the text a producer drew inside form XObjects
(:doc:`examples/extract_form_text`), but cannot write or fill a form.

Render pages to images
~~~~~~~~~~~~~~~~~~~~~~

Use ``PyMuPDF`` or ``pypdfium2``. pdfreader can extract the embedded images and
convert supported ones with Pillow, but it does not draw a page, and its
conversion skips some colour spaces and filters (:doc:`images`).

Merge, split, rotate or repair
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Use ``pypdf``, ``pikepdf`` or ``PyMuPDF``. ``pikepdf`` is aimed at people who
know PDF structure and need faithful rewriting or repair.

Process very large files
~~~~~~~~~~~~~~~~~~~~~~~~

pdfreader resolves objects lazily and offers opt-in bounded caches and
page-at-a-time streaming (:doc:`large-files`, :doc:`streaming`). Being pure
Python, it is generally expected to be slower than native engines such as
MuPDF on CPU-heavy work, so measure both memory and time on your own files.
The optional ``use_mmap`` mode keeps an in-memory snapshot of the file and
does not lower peak memory.

Inspect a broken or unusual PDF
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

pdfreader is designed for looking at what is in the file: catalog, page tree,
indirect objects, raw or decoded streams, fonts and CMaps. It can do limited
best-effort lookup when the cross-reference data is damaged, but it does not
repair files (:doc:`malformed-pdfs`). ``pikepdf`` is the stronger choice when
you need to repair or rewrite, and ``pypdf`` and ``PyMuPDF`` also try to
recover damaged files. Behaviour on damaged input varies by file, so test
each candidate on your corpus.

Find out why some characters are missing or wrong
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

pdfreader can collect structured diagnostics for glyph codes it cannot map to
Unicode and accept a document-local resolver (:doc:`text-extraction`).

What pdfreader looks like
-------------------------

.. doctest::

  >>> from pdfreader import SimplePDFViewer
  >>> with open(sample, "rb") as stream:
  ...     viewer = SimplePDFViewer(stream)
  ...     viewer.navigate(1)
  ...     viewer.render()
  ...     first_page_text = "".join(viewer.canvas.strings)
  >>> first_page_text.strip()[:28]
  'Alderbrook Community Library'

When not to use pdfreader
-------------------------

* You need to create, modify, merge, split or sign PDFs.
* You need rendered page images or non-PDF formats.
* You need text in visual reading order, columns or tables.
* You need OCR (it only decodes text that is encoded in the file).
* You need maximum speed on large batches; it is pure Python.
* You need to fill, flatten or validate interactive form fields (it only reads
  them, see :doc:`forms`).
* You must open files protected by a public-key security handler (see
  :doc:`pdf-compatibility`).
* You need to verify digital signatures (it reports signature metadata but
  never validates a signature or a certificate, see :doc:`signatures`), to
  write or modify embedded files, or to read related files, portfolio folders
  or embedded files outside the name tree, annotations and ``/AF`` entries
  (:doc:`attachments`; the :ref:`known gaps <compat-gaps>` list the tracking
  issues).
* You need image decoding for JBIG2 streams (JPEG 2000 needs a Pillow built
  with OpenJPEG) or colour-managed conversion (ICC profiles are ignored and ``CalGray``/``CalRGB`` are only approximated; see
  :doc:`pdf-compatibility` and :doc:`images`). Soft masks and colour-key masks
  are available as an alpha channel on request (:ref:`image-masks`).

pdfreader targets the PDF 1.7 data model and recognizes PDF 2.0 file headers;
it does not claim full ISO 32000-2 support. Its runtime dependencies are
``bitarray``, ``pillow``, ``pycryptodome`` and ``python-dateutil`` (plus
``importlib_resources`` on older Pythons); no separate PDF engine is needed.
It ships type stubs and a ``pdfreader`` command-line tool that prints text,
metadata and image descriptors as text or JSON (:doc:`cli`).

Where to check the other projects
---------------------------------

* `pypdf documentation <https://pypdf.readthedocs.io/en/stable/>`_, including
  its `installation guide
  <https://pypdf.readthedocs.io/en/stable/user/installation.html>`_ for extras
* `pdfplumber on GitHub <https://github.com/jsvine/pdfplumber>`_
* `pdfminer.six on GitHub <https://github.com/pdfminer/pdfminer.six>`_
* `PyMuPDF documentation <https://pymupdf.readthedocs.io/en/latest/>`_,
  including its `about page
  <https://pymupdf.readthedocs.io/en/latest/about.html>`_ on licensing
* `pikepdf documentation <https://pikepdf.readthedocs.io/en/latest/>`_
* `pypdfium2 on GitHub <https://github.com/pypdfium2-team/pypdfium2>`_

Continue with pdfreader in :doc:`tutorial`, :doc:`faq`, :doc:`metadata`,
:doc:`streaming` and :doc:`large-files`.
