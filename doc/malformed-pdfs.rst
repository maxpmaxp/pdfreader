.. meta::
   :description: Diagnose malformed or partially damaged PDF files with pdfreader parser exceptions, page-tree inspection, and best-effort object lookup.
   :og:title: Diagnose malformed PDFs with pdfreader
   :og:description: Separate parser failures from page-content failures and understand pdfreader's limited best-effort recovery for damaged PDF structure.
   :og:site_name: pdfreader documentation
   :og:type: article

Diagnose malformed PDFs with pdfreader
======================================

Read this page when a PDF fails to open, opens with missing content, or you
want to know how forgiving the parser is. It lists the exceptions to catch, the
damage that is repaired silently, and the limits of that recovery.

pdfreader parses the PDF structure directly. A file that opens in a desktop
viewer may still contain missing headers, invalid cross-reference data,
truncated streams, or objects that are not reachable through its index. Treat
successful parsing as a result to verify, not as proof that every object is
valid.

Capture parser failures
-----------------------

The parser reports structural failures through the broad
:class:`~pdfreader.exceptions.PDFException` boundary. Structural failures
use :class:`~pdfreader.exceptions.ParserException`,
:class:`~pdfreader.exceptions.EOFException` or
:class:`~pdfreader.exceptions.BufferReadError` (a read past the start or end of
the input, also a ``TypeError``); all are covered by
:class:`~pdfreader.exceptions.ParseException`. Filter, encryption,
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
``operator``, ``filter``, ``resource``, and ``recovery_action`` (a short hint
such as ``repair or replace the malformed PDF``). The exception
message is useful evidence, but it is not a repair diagnosis. It does not
include file paths, passwords, process state, or raw stream bytes. Some
programming and configuration errors remain ordinary ``TypeError``,
``ValueError``, or ``RuntimeError`` exceptions (see :doc:`api/exceptions`).
On heavily damaged files a few low-level failures can still surface as a
built-in ``KeyError``, ``TypeError`` or ``IndexError``;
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
   * - Empty file, or a very short file that is not a PDF (an HTML error page
       saved as ``.pdf``)
     - :class:`~pdfreader.exceptions.BufferReadError` ("Cannot read beyond the
       end of the buffer"); also a ``TypeError``
     - Check the file size and that it starts with ``%PDF-`` before opening.
   * - Longer text that is not a PDF, or a PDF with leading junk
     - :class:`~pdfreader.exceptions.ParserException` ("No PDF header found")
     - The header is not in the first 1024 bytes. Check for leading junk or a
       wrapper format (for example a download that added HTTP headers).
   * - The log shows ``Cannot read the cross-reference data ... rebuilding it
       by scanning the file``
     - No exception: the table was rebuilt (:ref:`malformed-xref-recovery`)
     - The ``startxref`` offset, the table or the trailer is damaged, or the
       file is truncated. The document opens, but verify what you read;
       ``document.recovery`` lists what was repaired.
   * - A file refuses to open with a limit message (``more than the limit of
       ... objects`` or ``chain of cross-reference sections is longer``)
     - :class:`~pdfreader.exceptions.ParserLimitError`
     - A safety limit was reached; the exception's ``context["resource"]``
       names it. Raise it for a trusted file, keep it for untrusted input
       (:doc:`safety-limits`).
   * - ``The cross-reference data is damaged ... cannot be recovered``
     - :class:`~pdfreader.exceptions.ParserException`
     - Neither a trailer, a cross-reference stream dictionary nor a document
       catalog could be found by scanning. The file is probably truncated
       (interrupted download or copy). Compare the size with the source.
   * - The PDF opens, but one page's text is empty and the log shows
       ``Skipping broken stream``
     - No exception; the filter logs and returns what it could decode (see
       :ref:`malformed-logging` for which filters keep partial data)
     - Damaged compressed data. Check the page with a second tool; see
       :ref:`malformed-logging`.
   * - Wrong or missing password
     - :class:`~pdfreader.exceptions.InvalidPasswordError` (an
       :class:`~pdfreader.exceptions.EncryptionException`; also a ``ValueError``)
     - Pass ``password=`` to :class:`~pdfreader.document.PDFDocument` or
       :class:`~pdfreader.viewer.SimplePDFViewer`.
   * - Page number out of range
     - :class:`~pdfreader.viewer.PageDoesNotExist` from the viewer (a
       :class:`~pdfreader.exceptions.NavigationException`);
       ``IndexError`` from :meth:`PDFDocument.page
       <pdfreader.document.PDFDocument.page>`
     - Check the page count before navigating.
   * - Unknown stream filter, or a filter entry of the wrong type
     - :class:`~pdfreader.exceptions.UnsupportedFilterError` or
       :class:`~pdfreader.exceptions.InvalidFilterError`
     - Read ``error.filter``. See :doc:`pdf-compatibility` for what is
       supported.
   * - A JPEG or CCITT stream that cannot be decoded
     - :class:`~pdfreader.exceptions.FilterException` (the base class of the
       two rows above)
     - Unlike Flate and the other simple filters, these do not return empty
       data.
   * - A ``FlateDecode``, ``LZWDecode`` or ``RunLengthDecode`` stream that
       expands to more than 512 MiB (a decompression bomb)
     - :class:`~pdfreader.exceptions.FilterLimitError` (a
       :class:`~pdfreader.exceptions.FilterException`)
     - Raise or remove ``pdfreader.filters.limits.MAX_DECODED_SIZE`` if the
       stream is genuine (:ref:`compat-filter-limit`).
   * - Arrays, dictionaries or strings nested more than 100 levels deep
     - :class:`~pdfreader.exceptions.ParserException`
     - Nothing to recover: real documents nest a few levels.
   * - Unsupported or damaged encryption
     - :class:`~pdfreader.exceptions.UnsupportedEncryptionError` or
       :class:`~pdfreader.exceptions.EncryptionException`
     - See :ref:`compat-encryption`.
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
  ...     'empty': b'',
  ...     'html page': b'<html>404</html>',
  ...     'no header': good.replace(b'%PDF-1.3', b'%XXX-1.3', 1),
  ...     'no startxref': good.replace(b'startxref', b'startxrex'),
  ...     'no %%EOF': good[:-60],
  ...     'nothing to recover': good.replace(b'startxref', b'startxrex')
  ...         .replace(b'trailer', b'trailex').replace(b'/Type /Catalog', b'/Type /Catalo_'),
  ... }
  >>> for name, data in cases.items():
  ...     try:
  ...         _ = PDFDocument(io.BytesIO(data))
  ...     except PDFException as error:
  ...         print(name, '->', type(error).__name__, '-', error)
  ...     else:
  ...         print(name, '-> opened')
  empty -> BufferReadError - Cannot read beyond the end of the buffer
  html page -> BufferReadError - Cannot read beyond the end of the buffer
  no header -> ParserException - No PDF header found
  no startxref -> opened
  no %%EOF -> opened
  nothing to recover -> ParserException - The cross-reference data is damaged (startxref not found) and the file cannot be recovered: no trailer or document catalog was found.

Catch input errors with one boundary:

.. code-block:: python

  from pdfreader import PDFDocument
  from pdfreader.exceptions import PDFException

  try:
      with open("suspect.pdf", "rb") as stream:
          document = PDFDocument(stream)
  except (PDFException, OSError) as error:
      print(type(error).__name__, error)

.. note::

   Empty and non-PDF input raises
   :class:`~pdfreader.exceptions.BufferReadError`, which is a ``PDFException``,
   so it needs no separate ``TypeError`` handler. A file shorter than 1024
   bytes opens normally when it is a valid PDF; when it is truncated, a file
   object opened from disk and an in-memory ``io.BytesIO`` of the same bytes
   both raise :class:`~pdfreader.exceptions.ParserException`. Treat it as a
   damaged or truncated input. Leading bytes before ``%PDF-`` are accepted
   (up to 1024 of them) and offsets counted either from the start of the file
   or from the header are followed.

.. _malformed-logging:

Lenient readings
----------------

Some damage is read the way other readers read it. Each case logs nothing
unless noted:

* A stream whose ``endstream`` keyword is missing keeps the number of bytes
  declared in ``/Length`` when that is usable, otherwise the bytes up to
  ``endobj`` or the end of the file. A warning is logged. Blanks between the
  ``stream`` keyword and the end of the line are not part of the data.
* In a content stream, a number with no digit (``-.``, ``.``, ``+-``) is read
  as ``0`` (a warning is logged), a doubled sign (``--5``) as one sign, and an
  exponent (``1e3``, ``2.5E-1``) as the number it means, although PDF syntax
  has none. Elsewhere in a file such a token raises
  :class:`~pdfreader.exceptions.ParserException`.
* If an xref section lists one object number twice, a row that locates the
  object wins over a free row.
* A ``/Parent`` that is not a dictionary ends the chain of inherited page
  resources, and an entry of ``/Kids`` that is not a dictionary is skipped
  (a warning is logged) by :meth:`~pdfreader.types.objects.PageTreeNode.pages`.

Library logging and silent damage
---------------------------------

Some damage does not raise. A Flate, LZW or ASCII85 stream that is truncated or
damaged part-way logs a warning and keeps the data decoded before the damage
(a Flate stream without its checksum and an ASCII85 stream without ``~>`` are
returned whole, bytes after ``~>`` are ignored); data with an incomplete last
predictor row is cut to whole rows. A stream that cannot be decoded at all, and a
RunLength stream, log ``Skipping broken stream`` and carry on with empty data for
that stream. An ASCIIHex stream with an invalid character logs the same message
and keeps the bytes before it. With Python's default logging setup, these
records go to standard error (most with a traceback). Text for the affected
page may then be empty. To make this visible in your application, configure
logging and inspect the result:

.. code-block:: python

  import logging
  logging.basicConfig(level=logging.WARNING)

The :doc:`command-line interface <cli>` also exits with status 0 for such a
file, but it discards the library's log records unless you pass ``-v``
(warnings and errors) or ``-vv`` (debug output with tracebacks); see
:ref:`cli-stderr`.

.. _malformed-xref-recovery:

Cross-reference recovery
------------------------

The cross-reference chain is read from the last ``startxref``. Each section of
the chain may be a classic table or a cross-reference stream, so files whose
newest section is one kind and whose ``/Prev`` is the other kind open, and the
``/XRefStm`` stream of a hybrid-reference file is read after the table of its
section (its entries replace the free entries of that table, as ISO 32000-1,
7.5.8.4 requires).

When the chain cannot be followed (a missing or wrong ``startxref``, a table
whose counts do not match, a missing ``trailer`` keyword, more than 1024 bytes
after ``%%EOF``, a truncated file) the parser logs a warning, scans the whole
file for ``N G obj`` and rebuilds the table. The last copy of an object wins,
as in an incremental update. The trailer is the merge of the ``trailer``
dictionaries and cross-reference stream dictionaries found; without any of them
the last ``/Type /Catalog`` object is the root. If there is no root,
:class:`~pdfreader.exceptions.ParserException` is raised. A catalog that lives
only inside an object stream cannot be found this way. A cyclic ``/Prev`` chain
is an error, not a reason to scan.

The scan is bounded by :class:`~pdfreader.SafetyLimits` (``max_objects``,
``max_xref_sections`` and ``recovery_work_factor``; :doc:`safety-limits`), and
what it did is available as data in :attr:`PDFDocument.recovery
<pdfreader.document.PDFDocument.recovery>`, for example::

    document = PDFDocument(stream)
    if document.recovery.recovered:
        print("cross-reference data rebuilt:", document.recovery.events[0].reason)

A file that opens cleanly has an empty report, so it is a cheap way to flag the
files whose content deserves a second look.

Best-effort recovery is not repair
-----------------------------------

The parser normally uses cross-reference tables or streams for object lookup.
The lookup order is: objects already read, the cross-reference data, and then a
brute-force scan that reads indirect objects one by one from the start of the
file. The scan runs only when a referenced object is missing from the index. If
the object is not found even after the scan, it is logged
(``Failed to locate ... assuming null``) and treated as the null object, so a
dangling reference gives ``None`` instead of an error. A copy that the scan
finds never replaces the object that a cross-reference entry points to, so
an older revision left in an incrementally updated file is not used. The parser can also
reload objects from recorded offsets when bounded caches evict them. This may
make a specific nonconforming file readable, but it is best-effort recovery, not
automatic PDF repair or validation.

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
found before it. A stream with no ``endstream`` at all is recovered with a
logged warning (see "Lenient readings" below): the declared ``/Length`` when it
ends before ``endobj``, else the bytes up to ``endobj`` or the end of the file.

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

.. _malformed-scan-counters:

Counting how often recovery ran
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

The parser counts its recovery paths. The counters are a diagnostic aid on the
parser object (``document.parser.boundary_scan_stats``, a plain dictionary
that only contains counters that fired); they are not part of the documented API
and may change:

``endstream_fallbacks``
  A stream was located by scanning for ``endstream`` because ``/Length`` was
  missing, unusable or wrong.

``length_fast_path``
  ``/Length n g R`` pointed at a plain integer object that was read without the
  full object parser.

``length_full_lookup``
  The referenced length object needed a regular object lookup (it is not a plain
  integer object, or it is not in the cross-reference data).

``inline_image_candidates_rejected``, ``inline_image_fallbacks``
  Inline image ``EI`` candidates that were skipped, and images ended by a
  loosely delimited ``EI`` (:ref:`malformed-inline-images`).

A file with no counters at all was read without any of these workarounds.

.. _malformed-inline-images:

Inline images
-------------

An inline image (``BI`` ... ``ID`` ... ``EI``) has no length, and binary data
may contain the bytes ``EI``. When the image has no filter, the parser computes
the expected data length from ``Width``, ``Height``, ``BitsPerComponent`` and
the colour space and prefers the ``EI`` that gives exactly that length.
Otherwise it takes the first ``EI`` that is delimited by whitespace and followed
by plausible content, and falls back to a loosely delimited ``EI`` when none
qualifies. A missing ``EI`` raises
:class:`~pdfreader.exceptions.ParserException` ("EI expected").

Encrypted files
---------------

Strings nested inside dictionaries and arrays of an encrypted object (for
example the entries of the Info dictionary) are decrypted with the key of their
object. Strings that cannot be decrypted are left unchanged. The encryption
dictionary itself, the trailer ``/ID`` and the ``/Contents`` of signature
dictionaries are never decrypted, as ISO 32000-1 requires (:doc:`metadata`).

Signatures
----------

``document.signatures`` (:doc:`signatures`) never raises for a damaged
signature (a reached safety limit, :class:`~pdfreader.exceptions.ParserLimitError`,
is the one exception). An AcroForm or ``/Fields`` entry of the wrong type, a ``/V`` that is
not a dictionary, a field tree that loops or nests deeper than 64 levels or
holds more than 100000 nodes, and an unreadable field object end the scan of
that branch (the last two with a logged warning) while the other signatures are
still listed. Inside a signature, a missing or wrongly typed string or date is
``None``, a ``/ByteRange`` that is not four integers inside the file around
the ``/Contents`` string gives ``byte_range_valid`` false, and ``/Contents``
that is not a valid CMS structure (BER with definite or indefinite lengths is
read; an indefinite structure without end-of-contents octets, nested deeper
than 32 levels or longer than 16 MiB is not) gives no certificates and only
has its trailing zero bytes removed.

Form fields
-----------

``document.form`` and ``document.form_fields`` (:doc:`forms`) never raise for a
damaged form. An ``/AcroForm`` that is not a dictionary gives ``None``, a
``/Fields`` that is not an array an empty form, and an entry that is not a
dictionary, a field tree that loops or nests deeper than 64 levels or holds more
than 100000 entries, and an unreadable field object end the walk of that branch
(a limit also sets ``form.truncated`` and logs a warning) while the other fields
are still listed. A parent whose kids were cut off is not listed as a field.
Inside a field a missing or wrongly typed ``/FT``, ``/V``, ``/Ff``, ``/Opt``,
``/Rect`` or ``/MaxLen`` gives ``unknown``, ``None``, ``0``, no options or no
rectangle, and a widget whose page cannot be found has ``page_number`` ``None``.
A damaged page tree only costs the page numbers.

Attachments
-----------

``document.attachments`` (:doc:`attachments`) never raises for a damaged file
specification (a reached safety limit, :class:`~pdfreader.exceptions.ParserLimitError`,
is the one exception, and it is raised from every handler). A name tree that
loops, nests deeper than 64 levels or holds more than 100000 nodes, a
``/Names`` array with an odd length, a key that is not a string, an entry that
is not a file specification, an unreadable object, and a page that cannot be
read end the scan of that branch (the cut-offs set
``document.attachments.truncated`` and log a warning) while the other files
are still listed. A file specification without an embedded stream, with an
``/EF`` entry that is not a dictionary or whose streams are missing, is listed
with ``has_embedded_data`` false and a text in ``problems``. A missing or
invalid ``/Size``, date or ``/CheckSum`` is ``None`` with a text in
``problems``. Reading the bytes raises
:class:`~pdfreader.exceptions.AttachmentError` for a file without embedded
data or an undecodable stream and
:class:`~pdfreader.exceptions.AttachmentLimitError` for a file that decodes to
more than the limit; a damaged Flate stream gives the readable prefix
(a damaged run-length stream gives nothing, see above) and, when the file
declares a size, a size that does not match. ``document.portfolio`` ignores a
``/Collection`` that is not a dictionary and schema fields that are not
dictionaries.

Useful limits and boundaries
----------------------------

* The PDF header must be discoverable in the parser's supported header window;
  a missing header is a structural error.
* A missing or invalid ``startxref`` or trailer is repaired by a scan when a
  root can be found (:ref:`malformed-xref-recovery`); an invalid object or page
  tree entry can fail at construction or later, when that value is requested. A missing or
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
