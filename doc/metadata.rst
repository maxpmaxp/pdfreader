.. meta::
   :description: Read PDF trailer metadata, parsed dates, and raw catalog metadata streams with pdfreader.
   :og:title: Read PDF metadata with pdfreader
   :og:description: Inspect the trailer Info dictionary through PDFDocument or SimplePDFViewer and access raw catalog metadata streams when present.
   :og:site_name: pdfreader documentation
   :og:type: article

Read PDF metadata with pdfreader
================================

Read this page to get the title, author and dates of a PDF, the PDF version and
page count, or the raw XMP packet.
:attr:`~pdfreader.document.PDFDocument.metadata` reads the document's trailer
Info dictionary. It returns a dictionary, or ``None`` when the file has no Info
entry (an empty Info dictionary gives ``{}``). Values stored as PDF byte
strings are decoded as UTF-8 when possible, and ``CreationDate`` and
``ModDate`` are converted to :class:`datetime.datetime` values when they match
the full PDF date format described below. Shortened or otherwise unrecognized
date strings remain strings.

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
``ModDate``. Do not assume that any particular key exists.

What the values look like depends on how the producer stored them:

* A literal string that is valid UTF-8 (this includes plain ASCII) becomes
  ``str``.
* A literal string that is not valid UTF-8, such as a PDFDocEncoding string with
  accented letters or a UTF-16BE string (starting with the bytes ``FE FF``),
  stays ``bytes``. Decode it yourself, for example
  ``value[2:].decode("utf-16-be")`` after the byte order mark.
* A hexadecimal string (``<FEFF0048...>``) in an unencrypted file is returned as
  its hexadecimal text, not decoded; the object is a
  :class:`~pdfreader.types.native.HexString`, so
  ``value.to_bytes()`` gives the bytes. (In encrypted files, decrypted strings
  are always bytes; see below.)
* Names, numbers and indirect references are returned as they are; a
  reference is not resolved.

Dates: datetime or original string
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Only ``CreationDate`` and ``ModDate`` are converted, and only when the whole
value has the form ``D:YYYYMMDDHHmmSS`` followed by ``+``, ``-`` or ``Z`` and
``HH'mm'`` (for example ``D:20240312091500+02'00'`` or
``D:20240312091500Z00'00'``). A date without the time zone part
(``D:20240312091500``), with ``Z`` alone, or cut short (``D:2024``) is left as
the original string, so one file can mix both. ``lantern-lane-menu-fonts.pdf``
has a ``CreationDate`` with ``Z`` only and a complete ``ModDate``:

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
of signature dictionaries are never encrypted and stay as stored. A UTF-16BE
title in an encrypted file therefore still arrives as ``bytes``. Revision 6
files cannot be opened at all (:ref:`compat-encryption`). The bundled
``encrypted-board-memo.pdf`` shows decrypted metadata:

.. doctest::

  >>> with open(os.path.join(samples_dir, 'encrypted-board-memo.pdf'), 'rb') as stream:
  ...     info = PDFDocument(stream, password='qwerty').metadata
  ...     print(info['Title'], '/', info['Author'])
  Spring seed order / Harbourlight treasurer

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

``filtered`` is the decoded stream bytes. If the file is encrypted with
``EncryptMetadata false`` the stream is stored unencrypted and is returned
as stored. Parsing XML, reconciling XMP with the trailer Info dictionary, and
interpreting application-specific fields are application responsibilities. The
standard library is enough for simple lookups:

.. doctest::

  >>> import xml.etree.ElementTree as ET
  >>> with open(os.path.join(samples_dir, 'lantern-lane-menu-fonts.pdf'), 'rb') as stream:
  ...     packet = PDFDocument(stream).root.Metadata.filtered
  >>> names = {'dc': 'http://purl.org/dc/elements/1.1/',
  ...          'rdf': 'http://www.w3.org/1999/02/22-rdf-syntax-ns#'}
  >>> [item.text for item in ET.fromstring(packet).iterfind('.//dc:title//rdf:li', names)]
  ['Lantern Lane Tea Room menu']

``xml.etree`` does not protect against maliciously crafted XML; for packets from
untrusted files use a hardened parser such as ``defusedxml``.

Version and page count
----------------------

The header version and the page count are not part of ``metadata``. The page
count is declared in the page tree root; pages are counted by walking the tree:

.. doctest::

  >>> with open(os.path.join(samples_dir, 'library-annual-report.pdf'), 'rb') as stream:
  ...     document = PDFDocument(stream)
  ...     print(document.header.version, document.root.Pages.Count)
  ...     print(len(list(document.pages())))
  1.6 12
  12

``Pages.Count`` is what the file claims and a damaged file may state a wrong
number, so count with ``pages()`` when it matters. The same values are in the
``document.pdf_version`` and ``document.page_count`` fields of the :doc:`cli` JSON report.

Read-only boundary
------------------

pdfreader does not write, normalize, or remove metadata. It also does not
claim that the Info dictionary and a catalog metadata stream are consistent.
Use a PDF writer when metadata must be changed, and preserve the original
values when auditability matters.

For catalog, page-tree, and stream access, see :doc:`api/document`. For a
comparison with PDF libraries that can modify documents, see :doc:`comparison`.
