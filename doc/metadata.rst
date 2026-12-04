.. meta::
   :description: Read PDF trailer metadata, parsed dates, and raw catalog metadata streams with pdfreader.
   :og:title: Read PDF metadata with pdfreader
   :og:description: Inspect the trailer Info dictionary through PDFDocument or SimplePDFViewer and access raw catalog metadata streams when present.
   :og:site_name: pdfreader documentation
   :og:type: article

Read PDF metadata with pdfreader
================================

:attr:`~pdfreader.document.PDFDocument.metadata` reads the document's trailer
Info dictionary. It returns a dictionary or ``None`` when the file has no Info
entry. Values stored as PDF byte strings are decoded when possible, and
``CreationDate`` and ``ModDate`` are converted to
:class:`datetime.datetime` values when they match the parser's full PDF date
format. Shortened or otherwise unrecognized date strings remain strings.

Read the Info dictionary
------------------------

Keep the binary file open while the document is in use. This example reads
the bundled ``annotated-garden-notice.pdf``:

.. doctest::

  >>> from pdfreader import PDFDocument
  >>> with open(os.path.join(samples_dir, 'annotated-garden-notice.pdf'), 'rb') as stream:
  ...     document = PDFDocument(stream)
  ...     info = document.metadata or {}
  ...     for key, value in sorted(info.items()):
  ...         print("{}: {}".format(key, value))
  CreationDate: 2023-03-14 09:15:00+00:00
  Creator: Gardenpress
  ModDate: 2023-03-14 09:15:00+00:00
  Producer: Fictional OS Version 12.1 (Build 12A100) PDFContext
  Title: Marrowfield spring planting notice

The keys depend on the source PDF. Common entries include ``Title``,
``Author``, ``Subject``, ``Creator``, ``Producer``, ``CreationDate``, and
``ModDate``. Do not assume that any particular key exists or that an invalid
value can be decoded; an unrecognizable byte value remains a byte string.

Dates: datetime or original string
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

A date that matches the full PDF date format becomes a
:class:`datetime.datetime`. Anything else is left as the original string, so
one file can mix both. ``lantern-lane-menu-fonts.pdf`` has a ``CreationDate`` without a
time zone offset and a complete ``ModDate``:

.. doctest::

  >>> with open(os.path.join(samples_dir, 'lantern-lane-menu-fonts.pdf'), 'rb') as stream:
  ...     info = PDFDocument(stream).metadata
  ...     print(repr(info['CreationDate']))
  ...     print(type(info['ModDate']).__name__)
  'D:20240312091500Z'
  datetime

Test with ``isinstance(value, datetime.datetime)`` before using a date.

The viewer exposes the same document-level metadata through
:attr:`~pdfreader.viewer.SimplePDFViewer.metadata`:

.. doctest::

  >>> from pdfreader import SimplePDFViewer
  >>> with open(os.path.join(samples_dir, 'annotated-garden-notice.pdf'), 'rb') as stream:
  ...     viewer = SimplePDFViewer(stream)
  ...     viewer.metadata['Title']
  'Marrowfield spring planting notice'

Encrypted files
~~~~~~~~~~~~~~~

Strings of an encrypted PDF are decrypted with the password given to
:class:`~pdfreader.document.PDFDocument`. Decrypted strings are always byte
strings, also when the file stores them as hexadecimal strings, so
``metadata`` returns readable text for ``/Title`` and the other Info entries.
Strings of the encryption dictionary, the trailer ``/ID`` and the ``/Contents``
of signature dictionaries are never encrypted and stay as stored.

Read metadata from the command line
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

The :doc:`cli` writes metadata under ``document.metadata`` in its JSON report.
Dates are ISO 8601 strings there (or the original string when the PDF date was
not fully parseable), and byte values appear as ``{"type": "bytes", ...}``
objects with a length and SHA-256 digest instead of their content:

.. code-block:: console

  $ pdfreader --json annotated-garden-notice.pdf | jq -c '.document.metadata'
  {"CreationDate":"2023-03-14T09:15:00+00:00","Creator":"Gardenpress","ModDate":"2023-03-14T09:15:00+00:00","Producer":"Fictional OS Version 12.1 (Build 12A100) PDFContext","Title":"Marrowfield spring planting notice"}

Access a raw catalog metadata stream
-------------------------------------

The ``metadata`` property is not an XMP parser. If the catalog contains a
metadata stream, inspect its PDF object separately. ``root.Metadata`` is
``None`` when the catalog has none (as in ``annotated-garden-notice.pdf``); ``lantern-lane-menu-fonts.pdf``
has one:

.. doctest::

  >>> with open(os.path.join(samples_dir, 'lantern-lane-menu-fonts.pdf'), 'rb') as stream:
  ...     document = PDFDocument(stream)
  ...     metadata_stream = document.root.Metadata
  ...     if metadata_stream is not None:
  ...         raw_xmp = metadata_stream.filtered
  ...         print(raw_xmp[:30])
  b'<?xpacket begin="\xef\xbb\xbf" id="W5M0'

``filtered`` is the decoded stream bytes. Parsing XML, reconciling XMP with
the trailer Info dictionary, and interpreting application-specific fields are
application responsibilities.

Read-only boundary
------------------

pdfreader does not write, normalize, or remove metadata. It also does not
claim that the Info dictionary and a catalog metadata stream are consistent.
Use a PDF writer when metadata must be changed, and preserve the original
values when auditability matters.

For catalog, page-tree, and stream access, see :doc:`api/document`. For a
comparison with PDF libraries that can modify documents, see :doc:`comparison`.
