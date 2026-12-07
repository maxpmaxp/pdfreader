.. meta::
   :description: List and read the files embedded in a PDF in Python with pdfreader: names, types, sizes, checksums, size-limited bytes, portfolios and safe extraction.
   :og:title: Read PDF attachments and portfolios with pdfreader
   :og:description: List the files embedded in a PDF, read their metadata and decode their bytes on request under a size limit, with diagnostics when the declared size or checksum disagrees with the data. Nothing is written to disk.
   :og:site_name: pdfreader documentation
   :og:type: article

Read PDF attachments and portfolios with pdfreader
==================================================

Read this page to list the files embedded in a PDF, to see what the file says
about each of them (name, description, type, size, dates, checksum), and to
decode the bytes of the ones you want under a size limit.
:attr:`~pdfreader.document.PDFDocument.attachments` returns one
:class:`~pdfreader.attachments.Attachment` per file specification, and
:attr:`~pdfreader.document.PDFDocument.portfolio` returns the portfolio
settings of a document that is a PDF portfolio.

.. warning::

   **An attachment is untrusted input.** Names, sizes, checksums and types are
   claims made by whoever created the file. pdfreader never writes a file and
   never turns a name into a path: choosing the destination and cleaning the
   name is your job (see :ref:`attachments-safe-extraction`). The declared size
   and the ``/CheckSum`` are never trusted; they are compared with the decoded
   data and a difference is reported. The checksum of the file format is an
   MD5, an integrity hint that anyone who can change the file can change too,
   not protection against tampering. Never open or run an extracted file only
   because the PDF says what it is.

List the attachments
--------------------

Keep the binary file open while the document is in use. The bundled
``harbour-newsletter-attachments.pdf`` is a fictional newsletter that keeps
files in every place a PDF can keep them; it also has a few deliberate
problems, which the next sections look at:

.. doctest::

  >>> with open(os.path.join(samples_dir, 'harbour-newsletter-attachments.pdf'), 'rb') as stream:
  ...     document = PDFDocument(stream)
  ...     for item in document.attachments:
  ...         print(item.name, '|', item.mime_type, '|', item.declared_size, '|', item.has_embedded_data)
  minutes.txt | text/plain | 71 | True
  minutes.txt | text/plain | 70 | True
  allotments.csv | text/csv | 68 | True
  draft map été.svg | image/svg+xml | 65 | True
  https://example.org/harbour-lane/plans.pdf | None | None | False
  seed-list.txt | text/plain | 30 | True
  z-bare | None | None | True
  newsletter.json | application/json | 27 | True

The list is built again on every access and is empty when the document has no
attachments; :class:`~pdfreader.exceptions.NavigationException` is raised once
the document is closed. Listing reads the dictionaries and the (still encoded)
embedded file streams but decodes nothing.

Where attachments are found
---------------------------

Every file specification that the following places refer to is listed, in this
order, and an object that several places refer to is listed once with all of its
places in ``sources`` (a tuple of
:class:`~pdfreader.attachments.AttachmentSource`):

``name_tree``
  The catalog ``/Names /EmbeddedFiles`` name tree: ``/Names`` leaves and
  ``/Kids`` nodes, depth first in the stored order. ``/Limits`` are not used
  (they are optional hints that a damaged file may get wrong). ``name`` is the
  key of the entry.

``catalog_af``, ``page_af``, ``annotation_af``
  ``/AF`` associated files arrays (PDF 2.0, used by invoice formats such as
  ZUGFeRD and Factur-X) of the catalog, of a page and of an annotation;
  ``page_number`` is the one-based page for the last two.
  ``relationship`` holds the ``/AFRelationship`` name.

``annotation``
  The ``/FS`` of a ``FileAttachment`` annotation (the paper clip or push pin
  drawn on a page); ``page_number`` is its page.

.. doctest::

  >>> with open(os.path.join(samples_dir, 'harbour-newsletter-attachments.pdf'), 'rb') as stream:
  ...     for item in PDFDocument(stream).attachments:
  ...         if item.name in ('seed-list.txt', 'newsletter.json'):
  ...             print(item.name, item.relationship, [tuple(source) for source in item.sources])
  seed-list.txt None [('name_tree', None, 'f-seeds'), ('annotation', 1, None)]
  newsletter.json Data [('catalog_af', None, None)]

Finding files in annotations and ``/AF`` entries needs a look at every page and
annotation of the document, so a document with very many annotations takes
longer than one that only has a name tree. Attachments that live only in other
places (for example an ``/AF`` entry of a structure element or of a form
XObject) are not listed.

What an Attachment holds
------------------------

All values are reported as stored; a missing, wrongly typed or invalid entry is
``None`` and, when it is worth knowing, a short text is added to ``problems``
(nothing raises).

``name``
  The best name: ``unicode_name``, else ``file_name``, else the legacy platform
  names, else the key of the name tree entry; an empty string counts as no
  name (``None`` when there is nothing).
  Treat it as untrusted text: names can be empty, repeated, hold directory
  parts, ``..``, control characters or a URL, and are never joined to a path by
  the library.

``unicode_name``, ``file_name``, ``dos_name``, ``mac_name``, ``unix_name``, ``tree_name``
  ``/UF`` (Unicode), ``/F``, the legacy ``/DOS``, ``/Mac`` and ``/Unix`` names,
  and the key of the first name tree entry that refers to the file.

``description``
  ``/Desc``.

``mime_type``
  The ``/Subtype`` name of the embedded file stream, ``application/pdf`` for
  ``/application#2Fpdf``.

``declared_size``
  ``/Params /Size``: the size the file declares for the decoded data.

``created``, ``modified``, ``created_raw``, ``modified_raw``
  ``/Params /CreationDate`` and ``/ModDate`` as ``datetime`` (``None`` when
  they are not a valid PDF date) and as stored.

``checksum``
  ``/Params /CheckSum``, 16 bytes: the MD5 of the decoded data.

``relationship``
  ``/AFRelationship`` (``Source``, ``Data``, ``Alternative``, ``Supplement``,
  ``EncryptedPayload``, ``FormData``, ``Schema`` or ``Unspecified``).

``file_system``
  ``/FS``; ``URL`` means the file specification is a web address.

``has_embedded_data``
  ``True`` when there is an embedded file stream: ``/EF /F``, else ``/UF``,
  ``/DOS``, ``/Mac`` or ``/Unix``. A file specification without one (a path, a
  URL, a plain string, or an ``/EF`` that holds no stream) is still listed, with
  ``has_embedded_data`` false and the reason in ``problems`` when the entry is
  damaged. :meth:`~pdfreader.attachments.Attachment.read` then raises
  :class:`~pdfreader.exceptions.AttachmentError`.

``collection_item``
  The portfolio values of the file (see :ref:`attachments-portfolios`).

Instances are read-only, comparable and hashable.

Read the bytes
--------------

The data is decoded only when you ask, every time you ask, and nothing is kept:

.. doctest::

  >>> with open(os.path.join(samples_dir, 'harbour-newsletter-attachments.pdf'), 'rb') as stream:
  ...     document = PDFDocument(stream)
  ...     item = document.attachments[0]
  ...     item.read()
  b'Minutes, 12 March: the cooperative votes to buy forty bags of compost.\n'

:meth:`~pdfreader.attachments.Attachment.read` returns ``bytes``,
:meth:`~pdfreader.attachments.Attachment.open` a new in-memory binary file with
the same bytes, and :meth:`~pdfreader.attachments.Attachment.check` an
:class:`~pdfreader.attachments.AttachmentCheck` with the bytes and what they
say about the metadata:

.. doctest::

  >>> with open(os.path.join(samples_dir, 'harbour-newsletter-attachments.pdf'), 'rb') as stream:
  ...     for item in PDFDocument(stream).attachments:
  ...         if item.has_embedded_data and item.name in ('allotments.csv', 'draft map été.svg'):
  ...             result = item.check()
  ...             print(item.name, result.size, result.size_matches, result.checksum_matches)
  ...             print('  ', result.diagnostics)
  allotments.csv 59 False True
     ('the decoded size is 59 bytes but /Size declares 68',)
  draft map été.svg 65 True False
     ('the MD5 of the decoded data differs from /CheckSum',)

``size_matches`` and ``checksum_matches`` are ``True`` or ``False`` when the
file declared a size or a usable checksum, and ``None`` when it did not (or the
checksum is not 16 bytes, or this Python has no MD5). A difference is never an
exception: the bytes are returned and you decide what a mismatch means.
``read`` and ``open`` log each difference as a warning.

Size limit
~~~~~~~~~~

An attachment is the classic carrier of a decompression bomb: a few kilobytes
that decode to gigabytes. ``read``, ``open`` and ``check`` take
``max_bytes`` (default 256 MiB, ``pdfreader.attachments.DEFAULT_MAX_BYTES``)
and raise :class:`~pdfreader.exceptions.AttachmentLimitError` when the decoded
file is larger. The limit is enforced while the stream is decoded, so the
decoder stops at the limit instead of producing the whole file first. The
declared ``/Size`` is never used to accept or reject a file, since it is only a
claim. ``max_bytes=None`` removes the limit of the call; the global
``pdfreader.filters.limits.MAX_DECODED_SIZE`` (512 MiB by default,
:doc:`safety-limits`) still applies and also raises
:class:`~pdfreader.exceptions.AttachmentLimitError`.

.. doctest::

  >>> from pdfreader.exceptions import AttachmentLimitError
  >>> with open(os.path.join(samples_dir, 'harbour-newsletter-attachments.pdf'), 'rb') as stream:
  ...     item = PDFDocument(stream).attachments[0]
  ...     try:
  ...         item.read(max_bytes=10)
  ...     except AttachmentLimitError as error:
  ...         print(error)
  The embedded file is larger than the limit of 10 bytes.

Choose a limit that fits what you will do with the bytes, and check
``has_embedded_data`` before reading.

.. _attachments-safe-extraction:

Extract files safely
--------------------

pdfreader never writes a file. If you save attachments, pick the directory
yourself and make a plain, unique file name from the untrusted one: drop every
directory part (so ``..`` and absolute paths cannot lead anywhere), drop
control characters and the characters Windows forbids in names (``:`` also
starts an alternate data stream or a drive), avoid names the operating system
treats specially, keep names unique (duplicates are common: the sample has two
``minutes.txt``) and never overwrite an existing file.

.. doctest::

  >>> import os, re, tempfile, unicodedata
  >>> RESERVED = {'CON', 'PRN', 'AUX', 'NUL'} | {'COM%d' % n for n in range(1, 10)} | {'LPT%d' % n for n in range(1, 10)}
  >>> def safe_name(name, taken, default='attachment', limit=120):
  ...     """A plain file name made from untrusted text, unique in ``taken`` (lower case)."""
  ...     name = (name or '').replace('\\', '/').rsplit('/', 1)[-1]
  ...     name = ''.join(c for c in name if unicodedata.category(c)[0] != 'C')
  ...     name = re.sub(r'[<>:"|?*]', '_', name).strip(' .')[:limit]
  ...     if not name or name.split('.')[0].strip().upper() in RESERVED:
  ...         name = default + ('-' + name if name else '')
  ...     base, extension = os.path.splitext(name)
  ...     candidate, number = name, 1
  ...     while candidate.lower() in taken:
  ...         number += 1
  ...         candidate = '%s-%d%s' % (base, number, extension)
  ...     taken.add(candidate.lower())
  ...     return candidate
  >>> taken = set()
  >>> [safe_name(name, taken) for name in ('../../etc/cron.d/job', 'C:\\Users\\x\\a.txt', '..', '', 'nul.txt',
  ...                                     'bad\x00name.txt', 'a.txt', 'A.TXT', 'C:evil.txt', 'nul .txt', 'a.txt:ads')]
  ['job', 'a.txt', 'attachment', 'attachment-2', 'attachment-nul.txt', 'badname.txt', 'a-2.txt', 'A-3.TXT', 'C_evil.txt', 'attachment-nul .txt', 'a.txt_ads']

The function above is an example, adapt it to your platform. Writing is then a
loop that opens each file for exclusive creation (``'xb'``, which fails instead
of overwriting or following a symbolic link at the destination), applies a size
limit and keeps going when one file is unusable:

.. doctest::

  >>> from pdfreader.exceptions import AttachmentError
  >>> def extract_all(document, folder, max_bytes=10 * 1024 * 1024):
  ...     taken, saved = set(), []
  ...     for item in document.attachments:
  ...         if not item.has_embedded_data:
  ...             continue
  ...         try:
  ...             data = item.read(max_bytes=max_bytes)
  ...         except AttachmentError:
  ...             continue  # too large, undecodable: skip it, others may be fine
  ...         path = os.path.join(folder, safe_name(item.name, taken))
  ...         try:
  ...             with open(path, 'xb') as target:
  ...                 target.write(data)
  ...         except FileExistsError:
  ...             continue  # never overwrite what is already there
  ...         saved.append(os.path.basename(path))
  ...     return saved
  >>> with tempfile.TemporaryDirectory() as folder:
  ...     with open(os.path.join(samples_dir, 'harbour-newsletter-attachments.pdf'), 'rb') as stream:
  ...         print(extract_all(PDFDocument(stream), folder))
  ['minutes.txt', 'minutes-2.txt', 'allotments.csv', 'draft map été.svg', 'seed-list.txt', 'z-bare', 'newsletter.json']

.. _attachments-portfolios:

Portfolios
----------

A PDF portfolio (a PDF package) is a document whose catalog has a
``/Collection`` dictionary: the attachments are the content and the viewer
shows them as a table. :attr:`~pdfreader.document.PDFDocument.portfolio` returns
``None`` for a document without one, else a
:class:`~pdfreader.attachments.Portfolio` with the ``schema`` (a tuple of
:class:`~pdfreader.attachments.CollectionField`: key, column title, type,
order, visible, editable), the initial ``view`` (``D`` details, ``T`` tiles,
``H`` hidden), the ``initial_document`` name and the ``sort`` order. The files
themselves are in ``document.attachments``, and each one's values for the
schema fields (``/CI``) are in ``collection_item`` as
:class:`~pdfreader.attachments.CollectionEntry` tuples (key, value, prefix).
Values of a schema field of type ``D`` are parsed as dates.

.. doctest::

  >>> with open(os.path.join(samples_dir, 'harbour-newsletter-attachments.pdf'), 'rb') as stream:
  ...     document = PDFDocument(stream)
  ...     portfolio = document.portfolio
  ...     print(portfolio.view, portfolio.initial_document, portfolio.sort)
  ...     print([(field.key, field.name, field.field_type) for field in portfolio.schema])
  ...     for entry in document.attachments[1].collection_item:
  ...         print(entry.key, entry.value)
  D a-march (('Day', True),)
  [('Subject', 'Subject', 'S'), ('Day', 'Day', 'D')]
  Subject Meeting minutes
  Day 2024-04-09 00:00:00+00:00

The values and the schema are reported as stored; folders of a portfolio
(``/Folders``), navigators and the layout are not read.

Encrypted and damaged files
---------------------------

Strings of a file specification are decrypted with the document password like
any other string, and so are embedded file streams. A document can name a
separate crypt filter for them with ``/EFF`` in its encryption dictionary:
pdfreader applies it to streams of ``/Type /EmbeddedFile`` that name no crypt
filter of their own (an embedded file stream without ``/Type`` uses the default
stream filter ``/StmF``, :ref:`compat-encryption`). An ``/EFF`` that does not
name a filter of the document is ignored with a logged warning.

Reading follows the conventions of :doc:`malformed-pdfs`: listing does not raise
for a damaged file specification. The name tree is followed for at most 64
levels and 100000 nodes, an object reached twice is visited once, at most
100000 different file specifications and one million entries are looked at in
all, and when a limit cuts the search short ``document.attachments.truncated``
is true and a warning is logged. A missing or wrongly typed entry gives
``None`` and, for the entries that matter, a text in ``problems``; an object
that cannot be read is skipped with a logged warning while the others are still
listed. A reached safety limit of the document
(:class:`~pdfreader.exceptions.ParserLimitError`, :doc:`safety-limits`) is
never hidden: it is raised.

Read-only boundary
------------------

pdfreader does not create, change or remove attachments, does not write
extracted files, does not interpret the content of an attachment (a nested PDF
or an invoice XML is just bytes; open a nested PDF with
``PDFDocument(attachment.open())``), and does not read related files
(``/RF``), embedded file streams stored in other files, collection folders or
collection navigators. For the object model see :doc:`api/document`.
