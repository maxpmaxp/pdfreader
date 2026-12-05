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
entry (an empty Info dictionary gives ``{}``). PDF string values, literal or
hexadecimal, are decoded to ``str`` as PDF text strings (see below), and
``CreationDate`` and ``ModDate`` are converted to :class:`datetime.datetime`
values when they match the PDF date format described below. Unrecognized date
strings remain strings.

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

* A string is decoded as a PDF text string (ISO 32000, 7.9.2.2), whether it is
  written as a literal ``(...)`` or as hexadecimal ``<...>``. Text starting with
  the byte order mark ``FE FF`` is UTF-16BE (``FF FE``, UTF-16LE, is tolerated)
  and text starting with ``EF BB BF`` is UTF-8; the byte order mark is not part
  of the result. Any other text is UTF-8 when it is valid UTF-8 (this includes
  plain ASCII) and PDFDocEncoding otherwise, so ``(caf\351)`` gives
  ``'café'``. Language escape sequences (``ESC en ESC``) are removed.
* Decoding never raises. Bytes that cannot be decoded, and unpaired UTF-16
  surrogates, become U+FFFD (the replacement character), so every string value
  is a ``str`` that can be encoded as UTF-8. An odd number of hexadecimal
  digits is completed with a final ``0``, as the PDF specification says.
* Names, numbers and indirect references are returned as they are; a
  reference is not resolved.

Older releases returned hexadecimal strings as their digits, and UTF-16BE or
PDFDocEncoding strings as ``bytes``.

Dates: datetime or original string
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Only ``CreationDate`` and ``ModDate`` are converted. The value has the form
``D:YYYYMMDDHHmmSSOHH'mm'``, where ``O`` is ``+``, ``-`` or ``Z`` (uppercase
only). As the PDF specification allows, the trailing parts may be left out
(``D:2024``, ``D:20240312``, ``D:20240312091500Z``), and the closing apostrophe
or the minutes of the offset may be missing (``+02'00``, ``+02``). A missing
month or day is 1 and a missing time part is 0. A date without an offset gives
a naive :class:`datetime.datetime`; with an offset it is timezone aware.

Anything else stays the original string, so one file can mix both: a lowercase
``z``, an impossible date (``D:20240230``), an offset of 24 hours or more
(``+25'00'``, which no ``datetime`` can represent), or text that is not a date.
``lantern-lane-menu-fonts.pdf`` has a ``CreationDate`` with ``Z`` only and a
complete ``ModDate``:

.. doctest::

  >>> with open(os.path.join(samples_dir, 'lantern-lane-menu-fonts.pdf'), 'rb') as stream:
  ...     info = PDFDocument(stream).metadata
  ...     print(repr(info['CreationDate']))
  ...     print(type(info['ModDate']).__name__)
  datetime.datetime(2024, 3, 12, 9, 15, tzinfo=tzutc())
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
strings, also when the file stores them as hexadecimal strings, and
``metadata`` decodes them like any other text string, so it returns readable
text for ``/Title`` and the other Info entries. Strings of the encryption
dictionary, the trailer ``/ID`` and the ``/Contents`` of signature
dictionaries are never encrypted and stay as stored. Revision 6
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
Dates are ISO 8601 strings there (or the original string when the PDF date
could not be parsed) and text strings are decoded as described above:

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
