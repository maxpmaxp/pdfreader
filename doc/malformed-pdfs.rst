.. meta::
   :description: Diagnose malformed or partially damaged PDF files with pdfreader parser exceptions, page-tree inspection, and best-effort object lookup.
   :og:title: Diagnose malformed PDFs with pdfreader
   :og:description: Separate parser failures from page-content failures and understand pdfreader's limited best-effort recovery for damaged PDF structure.
   :og:site_name: pdfreader documentation
   :og:type: article

Diagnose malformed PDFs with pdfreader
======================================

pdfreader parses the PDF structure directly. A file that opens in a desktop
viewer may still contain missing headers, invalid cross-reference data,
truncated streams, or objects that are not reachable through its index. Treat
successful parsing as a result to verify, not as proof that every object is
valid.

Capture parser failures
-----------------------

The parser reports structural failures through the broad
:class:`~pdfreader.exceptions.PDFException` boundary. Structural failures
continue to use :class:`~pdfreader.exceptions.ParserException` or
:class:`~pdfreader.exceptions.EOFException` as focused compatibility types;
both are covered by :class:`~pdfreader.exceptions.ParseException`. Filter, encryption,
resource, navigation, and extraction failures have their own focused bases.
For an application-wide boundary, catch ``PDFException``:

.. code-block:: python

  from pdfreader import PDFDocument
  from pdfreader.exceptions import PDFException

  try:
      with open("suspect.pdf", "rb") as stream:
          document = PDFDocument(stream)
          print(document.header.version)
          print(document.page_tree_statistics)
  except PDFException as error:
      print("Could not read PDF: {}".format(error))

Inspect ``error.context`` for safe fields such as ``page``, ``object_ref``,
``operator``, ``filter``, ``resource``, and ``recovery_action``. The exception
message is useful evidence, but it is not a repair diagnosis. It does not
include file paths, passwords, process state, or raw stream bytes. Some
programming and configuration errors remain ordinary ``TypeError``,
``ValueError``, or ``RuntimeError`` exceptions (see :doc:`api/exceptions`).
On heavily damaged files a few low-level failures can still surface as a
built-in ``KeyError``, ``AttributeError``, ``TypeError`` or ``IndexError``;
a robust batch job should catch ``Exception`` around each file as a last
resort and report such a file as a bug.
Keep the input file and the operation that failed when reporting a
reproducible problem.

Separate structure from page content
-------------------------------------

If construction succeeds, inspect the document before rendering every page:

.. code-block:: python

  from pdfreader import PDFDocument

  with open("suspect.pdf", "rb") as stream:
      document = PDFDocument(stream)
      print("PDF version:", document.header.version)
      print("Pages indexed:", document.page_tree_statistics)

      page = document.page(1)
      print("First page:", page.MediaBox)

Then render one page at a time with
:class:`~pdfreader.viewer.SimplePDFViewer`. A failure while constructing the
document points to file structure, while a failure during page lookup or
rendering can be isolated to a page tree, resource, stream, font, or content
operator:

.. code-block:: python

  from pdfreader import SimplePDFViewer

  with open("suspect.pdf", "rb") as stream:
      viewer = SimplePDFViewer(stream)
      viewer.navigate(1)
      viewer.render()
      print(viewer.canvas.strings)

Troubleshoot by symptom
-----------------------

The table maps what you observe to the exception to catch. Every class below
is a subclass of :class:`~pdfreader.exceptions.PDFException` unless noted.
The "Observed" column was produced by damaging a copy of the bundled
``annotated-garden-notice.pdf`` as described.

.. list-table::
   :header-rows: 1
   :widths: 28 30 42

   * - Symptom
     - Exception
     - What to do
   * - Empty file, or bytes that are not a PDF (a text file, an HTML error
       page saved as ``.pdf``)
     - ``TypeError`` ("Cannot read beyond the end of the buffer") on this
       version; see the note below
     - Check the file size and that it starts with ``%PDF-`` before opening.
       Catch ``(PDFException, TypeError)`` at the boundary.
   * - ``No PDF header found``
     - :class:`~pdfreader.exceptions.ParserException`
     - The header is not near the start of the file. Check for leading junk
       or a wrapper format (for example a download that added HTTP headers).
   * - ``startxref not found`` or ``%%EOF not found``
     - :class:`~pdfreader.exceptions.ParserException`
     - The file is probably truncated (interrupted download or copy). Compare
       the size with the source.
   * - ``Invalid numeric token`` while reading the cross-reference data
     - :class:`~pdfreader.exceptions.ParserException`
     - The ``startxref`` offset points at the wrong place; the file was edited
       or rewritten by a tool that did not fix offsets.
   * - A truncated file whose cut falls inside the body
     - ``OSError`` (``Errno 22``) or ``ParserException``, depending on where
       the cut falls
     - Treat as truncation. ``OSError`` is not a ``PDFException``; catch it too.
   * - The PDF opens, but one page's text is empty and the log shows
       ``Skipping broken stream``
     - No exception; the filter logs and returns what it could decode
     - Damaged compressed data. Check the page with a second tool; see
       :ref:`malformed-logging`.
   * - Wrong or missing password
     - :class:`~pdfreader.exceptions.InvalidPasswordError` (an
       :class:`~pdfreader.exceptions.EncryptionException`; also a ``ValueError``)
     - Pass ``password=`` to :class:`~pdfreader.document.PDFDocument` or
       :class:`~pdfreader.viewer.SimplePDFViewer`.
   * - Page number out of range
     - :class:`~pdfreader.viewer.PageDoesNotExist` (a
       :class:`~pdfreader.exceptions.NavigationException`)
     - Check the page count before navigating.
   * - Unknown stream filter, or a filter entry of the wrong type
     - :class:`~pdfreader.exceptions.UnsupportedFilterError` or
       :class:`~pdfreader.exceptions.InvalidFilterError`
     - Read ``error.filter``. See :doc:`pdf-compatibility` for what is
       supported.
   * - Failure while interpreting page content
     - :class:`~pdfreader.exceptions.ExtractionException`
     - Read ``error.page`` and ``error.operator``; try other pages.

Reproduce the structural rows yourself. This builds damaged copies of a
sample PDF in memory and prints the exception class and message:

.. doctest::

  >>> import io
  >>> from pdfreader import PDFDocument
  >>> from pdfreader.exceptions import PDFException
  >>> sample = os.path.join(samples_dir, 'annotated-garden-notice.pdf')
  >>> with open(sample, 'rb') as stream:
  ...     good = stream.read()
  >>> cases = {
  ...     'no header': good.replace(b'%PDF-1.3', b'%XXX-1.3', 1),
  ...     'no startxref': good.replace(b'startxref', b'startxrex'),
  ...     'no %%EOF': good[:-60],
  ... }
  >>> for name, data in cases.items():
  ...     try:
  ...         PDFDocument(io.BytesIO(data))
  ...     except (PDFException, TypeError) as error:
  ...         print(name, '->', type(error).__name__, '-', error)
  no header -> ParserException - No PDF header found
  no startxref -> ParserException - startxref not found
  no %%EOF -> ParserException - %%EOF not found

Catch input errors with one boundary:

.. code-block:: python

  from pdfreader import PDFDocument
  from pdfreader.exceptions import PDFException

  try:
      with open("suspect.pdf", "rb") as stream:
          document = PDFDocument(stream)
  except (PDFException, TypeError, OSError) as error:
      print(type(error).__name__, error)

.. note::

   On this version, empty and non-PDF input raises a bare ``TypeError``.
   Another line of development adds a ``PDFException`` subclass for that case;
   until you are on a release that has it, ``except (PDFException, TypeError)``
   covers both. A ``TypeError`` can also come from a programming mistake, so
   log it instead of hiding it.

.. _malformed-logging:

Library logging and silent damage
---------------------------------

Some damage does not raise. When a Flate, ASCII85, ASCIIHex, LZW or RunLength
stream cannot be decoded, the filter logs ``Skipping broken stream`` and
carries on with empty data for that stream. An LZW stream damaged part-way
instead logs a warning and keeps the data decoded before the damage. With Python's default logging setup, that record and
its traceback go to standard error. Text for the affected page may then be
empty. To make this visible in your application, configure logging and
inspect the result:

.. code-block:: python

  import logging
  logging.basicConfig(level=logging.WARNING)

The :doc:`command-line interface <cli>` behaves the same way: it exits with
status 0 and prints those records on standard error.

Best-effort recovery is not repair
-----------------------------------

The parser normally uses cross-reference tables or streams for object lookup.
For some real-world files, a referenced object is not listed in the index; the
parser can fall back to scanning indirect objects and can reload objects from
recorded offsets when bounded caches evict them. This may make a specific
nonconforming file readable, but it is best-effort recovery, not automatic PDF
repair or validation.

Do not infer that an object is correct because it was found. Check the values
your application needs, and retain a fallback for a different PDF parser or a
repairing tool when the input is untrusted or business-critical. pdfreader does
not rewrite, sanitize, rasterize, or OCR a damaged file.

.. _malformed-stream-lengths:

Stream lengths
--------------

pdfreader treats a stream's ``/Length`` as a hint. It is used only when it is
an integer (not a real number, name, string, boolean or null), is not negative,
does not exceed the bytes left in the file, and is followed by ``endstream``.
This also applies when ``/Length`` is an indirect reference that resolves to
such a value. In every other case, including a missing ``/Length``, a reference
to an object that does not exist, a reference chain or cycle, and a length that
is too large, the parser scans for ``endstream`` instead and returns the data
found before it. A stream with no ``endstream`` at all still raises a
:class:`~pdfreader.exceptions.ParserException`.

Two attributes tell what happened, whichever way the length was found (direct
value, quick read of a plain integer object, full object lookup, or scanning):

* ``declared_length`` is what the file said and never changes: an integer, an
  :class:`~pdfreader.types.native.IndirectReference`, whatever other object was
  there, or ``None`` when ``/Length`` was missing.
* ``length`` is the length of the data actually returned, ``len(stream.stream)``.

The dictionary entry ``stream['Length']`` is kept for compatibility. It is the
integer when the file declared one or referred to an integer object, even if it
is wrong; it is the data length when ``/Length`` was missing; and it keeps the
declared reference when the reference could not be resolved to an integer. A
reference to a length object that is missing from the xref and is only found
by scanning is resolved when the scan has already reached that object by the
time the stream is returned; otherwise the entry still shows the reference. Use
``length`` when the real size matters.

A reference to an object that is not defined, for example one whose generation
number does not match, is the null object, as ISO 32000-1 requires; looking it
up ends after the file has been scanned once.

Useful limits and boundaries
----------------------------

* The PDF header must be discoverable in the parser's supported header window;
  a missing header is a structural error.
* A missing or invalid ``startxref``, trailer, object, or page tree entry can
  fail at construction or later, when that value is requested. A missing or
  unusable stream ``/Length`` does not: see :ref:`malformed-stream-lengths`.
* The parser targets the PDF 1.7 data model and recognizes a PDF 2.0 header,
  but PDF 2.0 feature support remains feature-specific. See
  :doc:`pdf-compatibility`.
* Keep a seekable binary stream open for the lifetime of a document or viewer;
  malformed-input diagnosis should use the original bytes, not a text-mode
  copy.

When opening a bug, provide a minimal shareable PDF, the operation that
failed, the full exception, and the expected result. The
:doc:`text-extraction` guide is the next step when the file parses but only
some glyphs are missing or incorrect.
