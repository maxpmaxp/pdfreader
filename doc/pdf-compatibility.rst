.. meta::
   :description: PDF compatibility of pdfreader: PDF 1.7 and 2.0 headers, which stream filters decode, which encryption revisions open, known gaps and how to report them.
   :og:title: PDF version, filter and encryption compatibility in pdfreader
   :og:description: See which PDF 1.7 and PDF 2.0 boundaries pdfreader recognizes, which filters and encryption revisions it supports, and what is still missing.
   :og:site_name: pdfreader documentation
   :og:type: article

PDF version, filter and encryption compatibility
================================================

Read this page to find out whether a particular PDF is likely to open: which
PDF version it declares, which stream filters pdfreader decodes, which
encryption handlers it can open, and which features are not implemented. The
tables describe the code of this version (0.4.0.dev0).

pdfreader targets the PDF 1.7 data model. It also recognizes the standard
``%PDF-2.0`` file header and exposes ``2.0`` through
:attr:`PDFDocument.header <pdfreader.document.PDFDocument.header>`.

Recognizing a PDF 2.0 header does not mean that every feature introduced by
ISO 32000-2 is implemented. PDF 2.0 files that use syntax and objects already
supported by pdfreader may work without changes, while newer feature-specific
objects or semantics still need separate implementation and tests. The AES-256
encryption of PDF 2.0 writers (revision 6) opens like any other supported
revision (:ref:`compat-encryption`).

Current compatibility boundary
------------------------------

.. list-table::
   :header-rows: 1
   :widths: 35 20 45

   * - Capability
     - Status
     - Notes
   * - PDF 1.x file-header recognition
     - Supported
     - Covered by parser tests for representative PDF 1.x versions.
   * - PDF 2.0 file-header recognition
     - Supported
     - ``%PDF-2.0`` is parsed and reported as version ``2.0``.
   * - Cross-reference structure
     - Supported
     - Classic tables, cross-reference streams, chains that mix both,
       hybrid-reference files (``/XRefStm``), incremental updates, junk before
       the header. A damaged table is rebuilt by a scan
       (:ref:`malformed-xref-recovery`).
   * - PDF 2.0 AES-256 encryption (revision 6)
     - Supported
     - User and owner passwords, ``EncryptMetadata false`` and ``Identity``
       crypt filters (:ref:`compat-encryption`).
   * - PDF 2.0 feature compliance
     - Feature-specific
     - Complete ISO 32000-2 compliance is not currently claimed.

Check which version a file declares
-----------------------------------

The declared version is read from the file header. It is a hint about which
features the producer may have used, not a guarantee:

.. doctest::

  >>> with open(os.path.join(samples_dir, 'annotated-garden-notice.pdf'), 'rb') as stream:
  ...     PDFDocument(stream).header.version
  '1.3'

The command line prints the same value as ``PDF version`` in the text report
and ``document.pdf_version`` in the JSON report (:doc:`cli`).

.. _compat-filters:

Stream filters
--------------

A stream filter is the compression or encoding applied to a stream. The table
comes from the filter registry (``pdfreader.filters``) and the filter modules
of this version. Filters named in a ``/Filter`` array are applied in order.

.. list-table::
   :header-rows: 1
   :widths: 32 18 50

   * - Filter (short name)
     - Decoded
     - Notes
   * - ``FlateDecode`` (``Fl``)
     - Yes
     - PNG predictors (``Predictor`` 10 to 15) and the TIFF predictor
       (``Predictor`` 2, for 1, 2, 4, 8 and 16 bits per component) are
       removed; the TIFF predictor with another depth raises
       :class:`~pdfreader.exceptions.UnsupportedFilterError`. A truncated or
       damaged stream, or one without its checksum, logs a warning and yields
       the bytes decoded before the damage, cut to whole predictor rows
       (:ref:`malformed-logging`). ``/Filter`` and ``/DecodeParms``, and the
       names and values inside them, may be indirect references.
   * - ``ASCII85Decode`` (``A85``)
     - Yes
     - A stream without the ``~>`` end marker, with bytes after it, or with
       an invalid character logs a warning and yields the data decoded before
       the problem (the whole stream when only the marker is missing).
   * - ``ASCIIHexDecode`` (``AHx``)
     - Yes
     - An invalid character is logged; the bytes decoded before it are
       returned.
   * - ``RunLengthDecode`` (``RL``)
     - Yes
     - A stream without the end-of-data byte (128) is logged and yields empty
       data.
   * - ``LZWDecode`` (``LZW``)
     - Yes
     - Both ``EarlyChange`` values are supported (default ``1``; any value
       other than ``0`` or ``1`` is logged and ignored). PNG and TIFF
       predictors are removed (as for ``FlateDecode``). A stream
       that is damaged part-way logs a warning and yields the data decoded
       before the damage (cut to whole predictor rows).
   * - ``DCTDecode`` (``DCT``)
     - Yes
     - Decoded with Pillow. ``Stream.filtered`` is the raw pixel data, not a
       JPEG file; :meth:`~pdfreader.types.objects.Image.to_Pillow` opens the
       JPEG file itself (:doc:`images`). A stream Pillow cannot read raises
       :class:`~pdfreader.exceptions.FilterException`.
   * - ``CCITTFaxDecode`` (``CCF``)
     - Yes
     - Group 3 one-dimensional (``K`` ``0``), mixed one- and two-dimensional
       Group 3 (``K`` greater than ``0``) and Group 4 (``K`` less than ``0``),
       with ``Columns``, ``Rows``, ``EndOfLine``, ``EncodedByteAlign``,
       ``EndOfBlock``, ``BlackIs1`` and ``DamagedRowsBeforeError``. To bound
       memory and time on hostile input, a stream is rejected when ``Columns``
       exceeds 131072 (``MAX_COLUMNS``), when it decodes to more than 1048576
       rows (``MAX_ROWS``), or when the image exceeds 2\ :sup:`30` pixels
       (``MAX_PIXELS``; 128 MiB packed; a 600 dpi A0 page is about 558 million
       pixels). A rejected or undecodable stream raises
       :class:`~pdfreader.exceptions.FilterException`. A Group 4 stream stops
       at ``Rows`` when it is a positive number. Uncompressed mode (extension
       ``0000001111``) is decoded in Group 4 data, with pixel ``1`` black and
       the tag bit ``1`` of the exit code a black run, as in ITU-T T.6 Table 4;
       it is not decoded in Group 3 data. Code words are read with lookup
       tables and ``b1`` and ``b2`` are found in lists of changing elements,
       not pixel by pixel, so a full-page Group 4 scan decodes about four times
       faster than before 0.4.0 (a 5000 x 7000 page in about 0.4 s) with
       byte-identical rows. When an image uses a CCITT filter,
       ``to_Pillow()`` cuts rows decoded with a wider ``Columns`` to the
       ``Width`` (:doc:`images`).
   * - ``JBIG2Decode``, ``JPXDecode``
     - No
     - A warning is logged and the raw, still-encoded bytes are returned from
       ``Stream.filtered``. ``to_Pillow()`` can still open a JPEG 2000 image
       when Pillow was built with OpenJPEG; JBIG2 images cannot be converted.
       Because JBIG2 data is never decoded, ``/Decode`` of a JBIG2 image
       (``[1 0]`` inverts the bilevel output) cannot be applied to a bitmap;
       it is applied to the encoded bytes only as far as the generic image
       code does, which gives no usable picture (:doc:`images`).
   * - ``Crypt``
     - Yes
     - Returns the data unchanged: strings and streams are decrypted while
       the document is read (:ref:`compat-encryption`), before any filter
       runs. A stream whose ``Crypt`` filter names ``Identity`` is not
       decrypted.
   * - Any other name
     - No
     - Raises :class:`~pdfreader.exceptions.UnsupportedFilterError`; a filter
       entry of the wrong type raises
       :class:`~pdfreader.exceptions.InvalidFilterError`.

.. _compat-filter-limit:

Decoded size limit
~~~~~~~~~~~~~~~~~~

A few hundred kilobytes of ``FlateDecode`` data can expand to hundreds of
megabytes, and a gigabyte of zeros to less than 2 MB. To keep hostile input from
exhausting memory, ``FlateDecode``, ``LZWDecode`` and ``RunLengthDecode`` raise
:class:`~pdfreader.exceptions.FilterLimitError` (a
:class:`~pdfreader.exceptions.FilterException`) as soon as one filter would
produce more than ``pdfreader.filters.limits.MAX_DECODED_SIZE`` bytes. The
default is 512 MiB, well above any ordinary content stream or image (an 8 bit
RGB image of 100 million pixels needs 300 MB). The same limit bounds the pixel
buffer that :meth:`~pdfreader.types.objects.Image.to_Pillow` builds
(:doc:`images`). The limit bounds memory, not time: a ``FlateDecode`` or
``LZWDecode`` stream with a predictor is still processed byte by byte in
Python (the PNG and TIFF predictor loops), so a stream that expands to the
limit can cost seconds of CPU before it is rejected or returned. Lower the
limit when you read untrusted files. Change it for the process, or set it to ``None`` to remove it:

.. code-block:: python

  import pdfreader.filters.limits

  pdfreader.filters.limits.MAX_DECODED_SIZE = 64 * 1024 ** 2   # 64 MiB
  pdfreader.filters.limits.MAX_DECODED_SIZE = None             # no limit

Every other decoding failure of the simple filters is logged on standard error
and does not raise:

.. doctest::

  >>> from pdfreader.filters import apply_filter, decoders_by_name
  >>> sorted(name for name in decoders_by_name if len(name) <= 3)
  ['A85', 'AHx', 'CCF', 'DCT', 'Fl', 'LZW', 'RL']
  >>> apply_filter("ASCIIHexDecode", b"48656c6c6f>")
  b'Hello'
  >>> from pdfreader.exceptions import UnsupportedFilterError
  >>> try:
  ...     apply_filter("NoSuchDecode", b"")
  ... except UnsupportedFilterError as error:
  ...     print(error.filter)
  NoSuchDecode

.. _compat-encryption:

Encryption
----------

pdfreader opens files protected by the Standard security handler and decrypts
strings and streams while it reads them. A password is passed as
``password=`` to :class:`~pdfreader.document.PDFDocument` or
:class:`~pdfreader.viewer.SimplePDFViewer`. If the empty password opens the
file, no password is needed.

.. list-table::
   :header-rows: 1
   :widths: 14 14 32 40

   * - ``V``
     - ``R``
     - Cipher
     - Notes
   * - 1, 2, 3
     - 2, 3
     - RC4 (40 to 128 bit)
     - Supported.
   * - 4
     - 4
     - RC4 (``V2``) or AES-128 (``AESV2``) crypt filters
       (``Identity`` is also honoured)
     - Supported. ``EncryptMetadata false`` is honoured: the metadata stream
       is then left as stored. A missing ``StmF`` or ``StrF`` and the crypt
       filter method ``None`` mean not encrypted, and a stream whose
       ``Crypt`` filter names ``Identity`` is left as stored.
   * - 5
     - 5
     - AES-256 (``AESV3``)
     - Supported (the Adobe extension level 3 scheme, deprecated by ISO 32000-2).
   * - 5
     - 6
     - AES-256 (``AESV3``), PDF 2.0
     - Supported. The password hash is the iterated hash of ISO 32000-2
       (algorithm 2.B). The ``/Perms`` entry is compared with the encryption
       dictionary and a mismatch is only logged as a warning, because writers
       get it wrong; it never decides whether the file opens. The file key is
       derived once, when the document is opened. A ``/U``, ``/O``, ``/UE`` or
       ``/OE`` entry that is too short raises
       :class:`~pdfreader.exceptions.EncryptionException`.
   * - any other
     - any other
     -
     - Raises :class:`~pdfreader.exceptions.UnsupportedEncryptionError`, as do
       a security handler other than ``Standard`` and an unknown crypt filter
       method.

A wrong or missing password raises
:class:`~pdfreader.exceptions.InvalidPasswordError`. An encryption dictionary
that is damaged (for example a missing ``O`` entry) raises
:class:`~pdfreader.exceptions.EncryptionException`, the common base class of all
three. Both the user and the owner password open a file.

**Passwords.** A ``bytes`` password is used exactly as given. A ``str`` is
encoded the way the specification asks for the revision of the file: as
Latin-1 for revisions 2 to 4 (ISO 32000-1, 7.6.3.3; ``"café"`` becomes
``b"caf\xe9"``) and, for revisions 5 and 6, as UTF-8 after the RFC 4013 (SASLprep)
preparation, which maps non-ASCII spaces to a space, removes characters that
map to nothing and normalizes with NFKC, so a composed and a decomposed
``"é"`` are the same password. When that form is not accepted, the UTF-8
encoding of the unchanged ``str`` is tried too (the only form used by earlier
releases) before :class:`~pdfreader.exceptions.InvalidPasswordError` is
raised. Pass ``bytes`` for any other encoding.

**Damaged encrypted data.** AES data that is shorter than its 16-byte
initialization vector, such as the empty stream that some writers emit,
decrypts to empty data. A partial trailing block cannot be decrypted and is
dropped. A warning is logged in both cases, except for data that is empty to
begin with. The password check is not affected: a wrong password is still
rejected when the file key is derived, and a stream whose padding is not valid
is returned as decrypted.

**Incremental updates.** The ``/Encrypt`` entry of the last trailer applies to
the whole file, as does the file identifier ``/ID``. An update trailer that
leaves out ``/Encrypt`` or ``/ID`` keeps the entry of the older trailer, since
an update cannot remove the encryption of a file. Encryption is a property of
the file and not of a revision: a file that an update turns into an encrypted
one, or whose update points ``/Encrypt`` at another dictionary, has all its
objects read with the dictionary of the last trailer, so the objects of earlier
revisions are not readable unless they were encrypted with it too.

.. doctest::

  >>> from pdfreader.exceptions import InvalidPasswordError
  >>> path = os.path.join(samples_dir, 'encrypted-board-memo.pdf')
  >>> with open(path, 'rb') as stream:
  ...     try:
  ...         PDFDocument(stream, password='wrong')
  ...     except InvalidPasswordError as error:
  ...         print(error)
  The PDF password is incorrect or access is not permitted.
  >>> with open(path, 'rb') as stream:
  ...     PDFDocument(stream, password='qwerty').metadata['Title']
  'Spring seed order'

Revision 6 files, which current PDF 2.0 writers and recent versions of several
tools use for AES-256, open with the user or the owner password like the other
revisions. Opening one runs the password hash of ISO 32000-2 a few times, which
takes a few milliseconds; the file key is derived once and reused for every
object. Encryption revisions other than 2 to 6, public-key security handlers
and unknown crypt filter methods still raise
:class:`~pdfreader.exceptions.UnsupportedEncryptionError`; catch it to fall back
to another library (:doc:`comparison`).

The only encrypted file exercised in these docs is the bundled
``encrypted-board-memo.pdf`` (AES-128, password ``qwerty``; :doc:`tutorial`).
The ``pdfreader`` command-line tool accepts the password with
``--password-file``, ``--password-env`` or ``--password``
(:ref:`cli-encrypted`). Strings nested in dictionaries and arrays are decrypted
with the key of their object; the encryption dictionary, the trailer ``/ID`` and
the ``/Contents`` of signature dictionaries are never encrypted (:doc:`metadata`).

.. _compat-gaps:

Names with non-ASCII characters
-------------------------------

A name is a sequence of bytes. pdfreader decodes each byte as one Latin-1
character, so ``/#C3#A9`` is the two-character string ``'Ã©'``. ISO 32000-2
says names are UTF-8; pdfreader deliberately does not follow it, because
decoding a name as UTF-8 only when it is valid UTF-8 makes two different names
(``/#C3#A9`` and ``/#E9``) the same dictionary key, and one entry silently
replaces the other. Latin-1 keeps every distinct name distinct and lets you
recover the exact bytes. To read a name as UTF-8 yourself::

  name.encode("latin-1").decode("utf-8", "replace")

ASCII names, which are all the names PDF itself defines, are not affected.

Known gaps
----------

These features are not implemented in this version. Each has a tracking issue
where you can follow progress or add a sample file.

.. list-table::
   :header-rows: 1
   :widths: 30 45 25

   * - Feature
     - What you get today
     - Issue
   * - Interactive form (AcroForm) fields
     - Read-only field API (:doc:`forms`): names, types, values, options,
       flags and widget pages and rectangles. XFA is only reported, not read;
       nothing is filled, validated or rendered. Text drawn inside form
       XObjects is extracted separately (:doc:`examples/extract_form_text`).
     - `#195 <https://github.com/maxpmaxp/pdfreader/issues/195>`_
   * - Embedded files and portfolios
     - Read-only attachment API (:doc:`attachments`): the name tree, file
       attachment annotations and ``/AF`` entries, names, descriptions, types,
       sizes, dates, checksums, lazy size-limited bytes and the portfolio
       schema with per-file values. Nothing is written to disk. Related files
       (``/RF``), collection folders and ``/AF`` entries of structure elements
       and XObjects are not read.
     - `#196 <https://github.com/maxpmaxp/pdfreader/issues/196>`_ (follow-up
       slices are listed in the pull request)
   * - Digital signatures
     - Signature metadata is read (:doc:`signatures`): signer, reason, time,
       byte range, coverage of the file and certificates held in the CMS data.
       Nothing is verified: no digest or signature check, no certificate
       chain, revocation or timestamp-authority validation.
     - `#54 <https://github.com/maxpmaxp/pdfreader/issues/54>`_ (verification
       is a separate, later phase)
   * - Layout-aware text
     - Text in content-stream order, no coordinates or columns
       (:doc:`text-extraction`).
     - `#187 <https://github.com/maxpmaxp/pdfreader/issues/187>`_
   * - Image transparency
     - ``to_Pillow(apply_mask=True)`` returns an ``RGBA`` image for ``SMask``
       soft masks (with ``Matte``), stencil ``Mask`` streams and colour-key
       ``Mask`` arrays; the default result has no alpha (:ref:`image-masks`).
       ``SMaskInData`` of JPEG 2000 images is honoured and their ``/Decode``
       is ignored, as the specification requires. CalGray and CalRGB are
       approximated in sRGB and the ICC ``Range`` is applied
       (:ref:`image-cal-spaces`); ICC profiles themselves are not applied.
     - `#268 <https://github.com/maxpmaxp/pdfreader/issues/268>`_
   * - Vector graphics
     - Not extracted; only image XObjects and inline images (:doc:`images`).
     - `#108 <https://github.com/maxpmaxp/pdfreader/issues/108>`_
   * - Parser safety limits
     - Configurable per-document limits for object counts, cross-reference
       chains, recovery work and nesting, next to the process-wide size limits
       (:doc:`safety-limits`). They bound memory and scanning, not CPU time;
       treat untrusted input with the usual care (resource limits, a separate
       process).
     - `#189 <https://github.com/maxpmaxp/pdfreader/issues/189>`_

Report a PDF 2.0 problem
------------------------

When a PDF 2.0 file fails, open a focused issue in the
`GitHub issue tracker <https://github.com/maxpmaxp/pdfreader/issues>`_. Include
a minimal shareable PDF when possible, the operation that fails, the exception
or incorrect result, and the expected behavior. Tracking concrete features
separately keeps compatibility claims reproducible and testable.
