.. meta::
   :description: PDF compatibility of pdfreader: PDF 1.7 and 2.0 header support, which stream filters decode, which encryption versions open, and how to report gaps.
   :og:title: PDF version, filter and encryption compatibility in pdfreader
   :og:description: See which PDF 1.7 and PDF 2.0 boundaries pdfreader recognizes and how to report a feature-specific failure.
   :og:site_name: pdfreader documentation
   :og:type: article

PDF version, filter and encryption compatibility
================================================

pdfreader targets the PDF 1.7 data model. It also recognizes the standard
``%PDF-2.0`` file header and exposes ``2.0`` through
:attr:`PDFDocument.header <pdfreader.document.PDFDocument.header>`.

Recognizing a PDF 2.0 header does not mean that every feature introduced by
ISO 32000-2 is implemented. PDF 2.0 files that use syntax and objects already
supported by pdfreader may work without changes, while newer feature-specific
objects or semantics still need separate implementation and tests.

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

Stream filters
--------------

A stream filter is the compression or encoding applied to a stream. These
tables come from the filter registry in the source of this version.

.. list-table::
   :header-rows: 1
   :widths: 32 18 50

   * - Filter (short name)
     - Decoded
     - Notes
   * - ``FlateDecode`` (``Fl``), ``ASCII85Decode`` (``A85``),
       ``ASCIIHexDecode`` (``AHx``), ``RunLengthDecode`` (``RL``)
     - Yes
     - A stream that cannot be decoded is logged and yields empty data
       (:ref:`malformed-logging`).
   * - ``LZWDecode`` (``LZW``)
     - Yes
     - Both ``EarlyChange`` values are supported (default ``1``; any value
       other than ``0`` or ``1`` is logged and ignored). A stream that is
       damaged part-way logs a warning and yields the data decoded before the
       damage; a stream that cannot be decoded at all yields empty data
       (:ref:`malformed-logging`).
   * - ``DCTDecode`` (``DCT``)
     - Yes
     - Uses Pillow.
   * - ``CCITTFaxDecode`` (``CCF``)
     - Yes
     - Group 3 one-dimensional (``K`` ``0``), mixed one- and two-dimensional
       Group 3 (``K`` greater than ``0``) and Group 4 (``K`` less than ``0``),
       with ``Columns``, ``Rows``, ``EndOfLine``, ``EncodedByteAlign``,
       ``EndOfBlock``, ``BlackIs1`` and ``DamagedRowsBeforeError``. To bound
       memory and time on hostile input, a stream is rejected as undecodable
       when ``Columns`` exceeds 131072, when it decodes to more than 1048576
       rows, or when the image exceeds 2\ :sup:`30` pixels (128 MiB packed;
       a 600 dpi A0 page is about 558 million pixels). A Group 4 stream stops
       at ``Rows`` when it is a positive number.
   * - ``JBIG2Decode``, ``JPXDecode``
     - No
     - A warning is logged and the raw, still-encoded bytes are returned.
   * - ``Crypt``
     - Yes
     - Applies when the file is encrypted.
   * - Any other name
     - No
     - Raises :class:`~pdfreader.exceptions.UnsupportedFilterError`.

Encryption
----------

The source registers a standard security handler for encryption versions
``V`` 1 to 5: ``V`` 1 to 3 (revisions 2 and 3, RC4), ``V`` 4 (revision 4, with
RC4 ``V2`` or AES-128 ``AESV2`` crypt filters) and ``V`` 5 (revision 5,
AES-256 ``AESV3``). Any other version or revision raises
:class:`~pdfreader.exceptions.UnsupportedEncryptionError`; a wrong password
raises :class:`~pdfreader.exceptions.InvalidPasswordError`. Revision 6, which
some newer writers use for AES-256, is not in the list of supported revisions.
This list comes from reading the source; the only encrypted file exercised
in these docs is the bundled ``encrypted-board-memo.pdf`` (:doc:`tutorial`). The command-line tool
cannot pass a password (:ref:`cli-encrypted`); use the Python API.

Report a PDF 2.0 problem
------------------------

When a PDF 2.0 file fails, open a focused issue in the
`GitHub issue tracker <https://github.com/maxpmaxp/pdfreader/issues>`_. Include
a minimal shareable PDF when possible, the operation that fails, the exception
or incorrect result, and the expected behavior. Tracking concrete features
separately keeps compatibility claims reproducible and testable.
