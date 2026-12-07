.. meta::
   :description: Safety limits of pdfreader for hostile or corrupt PDFs: nesting depth, object counts, cross-reference chains, decoded size, and how to set them.
   :og:title: Safety limits for untrusted PDFs in pdfreader
   :og:description: Which limits bound the memory, recursion and scanning work pdfreader spends on one PDF, their defaults, the exception raised when one trips, and how to configure them.
   :og:site_name: pdfreader documentation
   :og:type: article

Safety limits for untrusted PDFs in pdfreader
=============================================

A hostile or corrupt PDF can ask a parser for unbounded work: a million nested
arrays, a chain of cross-reference sections that never ends, a stream that
inflates to gigabytes, a file made of a million tiny objects that a recovery
scan has to read. pdfreader bounds each of these with a limit. A limit that is
reached raises an exception of the :class:`~pdfreader.exceptions.PDFException`
family (see :doc:`malformed-pdfs`) instead of exhausting memory or the
interpreter stack. The defaults are far above any real document; they exist to
stop runaway input, not to police large files.

.. warning::

   The limits bound memory, recursion depth and the *amount* of scanning. They
   are not a sandbox and not a time limit: parsing a large hostile file still
   costs CPU. Run untrusted files in a separate process with your own time and
   memory limits (``ulimit``, a container, a job timeout), and treat the limits
   here as the second line of defence.

Per-document limits
-------------------

:class:`~pdfreader.SafetyLimits` collects the limits that belong to one
document. Pass it as ``limits=`` when you open the document, exactly like
:class:`~pdfreader.CacheLimits`:

.. doctest::

  >>> import io
  >>> from pdfreader import PDFDocument, SafetyLimits, SimplePDFViewer
  >>> from pdfreader.exceptions import ParserLimitError
  >>> from pdfreader import _malformed
  >>> data = _malformed.many_objects(300)   # no cross-reference data: needs a scan
  >>> limits = SafetyLimits(max_objects=100)
  >>> try:
  ...     PDFDocument(io.BytesIO(data), limits=limits)
  ... except ParserLimitError as error:
  ...     print(error.context["resource"])
  max_objects
  >>> document = PDFDocument(io.BytesIO(data), limits=SafetyLimits(max_objects=None))
  >>> document.limits.max_objects is None
  True

``SimplePDFViewer(..., limits=...)`` takes the same argument and hands it to its
document. ``document.limits`` returns the limits in use.

.. list-table::
   :header-rows: 1
   :widths: 24 14 38 24

   * - Limit
     - Default
     - What it bounds
     - Raises
   * - ``max_objects``
     - 5,000,000
     - Indirect objects that the recovery scan (rebuilding a damaged
       cross-reference table) or the brute-force object lookup may register.
       ``None`` removes the limit.
     - :class:`~pdfreader.exceptions.ParserLimitError`
   * - ``max_xref_sections``
     - 10,000
     - Cross-reference sections followed through ``/Prev`` links (incremental
       updates). A chain that loops is rejected separately, whatever this
       limit. ``None`` removes the limit.
     - :class:`~pdfreader.exceptions.ParserLimitError`
   * - ``max_nesting_depth``
     - 100
     - Nesting of arrays, dictionaries and string parentheses in the objects of
       the document, including those inside object streams, to protect the
       interpreter stack. Content streams and CMaps keep the module default
       (``pdfreader.parsers.base.MAX_NESTING_DEPTH``). Always set.
     - :class:`~pdfreader.exceptions.ParserException`
   * - ``recovery_work_factor``
     - 4
     - Work the recovery scan may spend searching for the end of damaged
       streams, as a multiple of the file size plus 1 MiB. When it is spent,
       the remaining damaged streams are cut short instead of searched, so the
       scan stays linear. Always set; no exception, but a
       ``recovery_work_exhausted`` event in :ref:`document.recovery
       <safety-recovery-report>`.
     - nothing

A limit error is final: the parser does not try to recover from it, the
document does not open, and the exception names the limit
(``error.context["resource"]``) and how to raise it
(``error.context["recovery_action"]``).

The cross-reference limit counts sections, not entries: a normal file has one,
a file edited by many tools in turn has some dozens.

Process-wide limits
-------------------

These limits are module constants, shared by every document in the process.
Assign a new value before you open the file; they are not thread-safe to change
while other threads read.

.. list-table::
   :header-rows: 1
   :widths: 34 14 52

   * - Constant
     - Default
     - What it bounds
   * - ``pdfreader.filters.limits.MAX_DECODED_SIZE``
     - 512 MiB
     - Output of one ``FlateDecode``, ``LZWDecode`` or ``RunLengthDecode``
       filter, and the pixel buffer of ``Image.to_Pillow()``. Raises
       :class:`~pdfreader.exceptions.FilterLimitError`; ``None`` removes it
       (:ref:`compat-filter-limit`).
   * - ``pdfreader.filters.ccittfax.MAX_COLUMNS``, ``MAX_ROWS``, ``MAX_PIXELS``
     - 131,072; 1,048,576; 2\ :sup:`30`
     - Size of a ``CCITTFaxDecode`` bitmap; a larger image is rejected as invalid
       data (:doc:`pdf-compatibility`).
   * - ``pdfreader.parsers.base.MAX_NESTING_DEPTH``
     - 100
     - The default of ``SafetyLimits.max_nesting_depth``, read when a parser is
       created. Prefer the per-document limit.

Fixed bounds
------------

Some work is bounded by constants that cannot be configured because no real
file comes near them: a field tree of the signature scan deeper than 64 levels or
with more than 100,000 nodes (:doc:`signatures`), eager :meth:`~pdfreader.document.PDFDocument.build`
nesting beyond ``PDFDocument.max_build_depth`` (200), a page-tree or
cross-reference chain that revisits an object, the search for the end of a damaged stream
(bounded by the next ``endobj`` while recovering), and the number of stream
``/Length`` objects remembered while scanning.

.. _safety-recovery-report:

What was repaired: ``document.recovery``
----------------------------------------

Recovery is not silent. Every repair is logged *and* kept as data in
:attr:`PDFDocument.recovery <pdfreader.document.PDFDocument.recovery>`, a
:class:`~pdfreader.RecoveryReport`. It is empty (false) for a well-formed file:

.. doctest::

  >>> from pdfreader import _malformed
  >>> clean = PDFDocument(io.BytesIO(_malformed.build_pdf()))
  >>> bool(clean.recovery)
  False
  >>> damaged = PDFDocument(io.BytesIO(_malformed.build_pdf(startxref=3)))
  >>> damaged.recovery.recovered
  True
  >>> [event.kind for event in damaged.recovery]
  ['xref_rebuilt']
  >>> damaged.recovery.events[0].objects
  5
  >>> sorted(damaged.recovery.as_dict())
  ['bytes_scanned', 'dropped', 'events', 'objects_scanned', 'recovered']

Each :class:`~pdfreader.RecoveryEvent` has a ``kind``:

``xref_rebuilt``
  The ``startxref``, table or trailer could not be followed and the table was
  rebuilt by scanning the file (``reason`` is the parser's message, ``objects``
  and ``bytes_scanned`` say how much work it took).
``object_scan``
  Objects missing from the cross-reference data were found by scanning; one
  event counts them all.
``object_missing``
  An object could not be found and reads as the null object (``object_ref``).
``recovery_work_exhausted``
  The ``recovery_work_factor`` budget was spent.

The report keeps at most ``RecoveryReport.MAX_EVENTS`` (100) events and counts
the rest in ``dropped``, so a hostile file cannot grow it without bound. It
grows while you read: an object that is only looked up when a page is rendered
adds its event then. The ``pdfreader`` command line tool puts the same data in
its JSON report (``recovery``) and lists it under ``Recovery:`` in the
human-readable one (:doc:`cli`).

Choosing limits for untrusted input
-----------------------------------

For files from untrusted sources, lower the limits to what your documents need
and keep the work in a separate process:

.. code-block:: python

  import pdfreader.filters.limits
  from pdfreader import PDFDocument, SafetyLimits
  from pdfreader.exceptions import PDFException

  pdfreader.filters.limits.MAX_DECODED_SIZE = 64 * 1024 ** 2
  limits = SafetyLimits(max_objects=200000, max_xref_sections=500,
                        max_nesting_depth=50)
  try:
      with open("upload.pdf", "rb") as stream:
          document = PDFDocument(stream, limits=limits)
          ...
  except PDFException as error:
      print("rejected: {}".format(error))

Both :class:`~pdfreader.exceptions.ParserLimitError` and
:class:`~pdfreader.exceptions.FilterLimitError` are
:class:`~pdfreader.exceptions.PDFException` subclasses, so one ``except`` clause
covers every limit.

How the limits are tested
-------------------------

The repository keeps a small deterministic generator of synthetic malformed
files (``pdfreader/_malformed.py``) that the regression tests, the fuzz seed
corpus and the limit tests share. The ``fuzz`` targets run it, and mutations of
it, with tight limits to check that hostile input ends in a
:class:`~pdfreader.exceptions.PDFException` and never in a crash, a hang or an
unbounded allocation (see ``CONTRIBUTING.rst``).
