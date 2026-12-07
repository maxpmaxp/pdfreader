.. meta::
   :description: pdfreader exception hierarchy for PDF parsing, filters, encryption, navigation, resources, and extraction.
   :og:title: Handle pdfreader exceptions
   :og:description: Catch broad pdfreader failures or focused categories and inspect safe structured troubleshooting context.
   :og:site_name: pdfreader documentation
   :og:type: article

Handle pdfreader exceptions
===========================

Failures caused by PDF input or page-content interpretation derive from
:class:`~pdfreader.exceptions.PDFException`. Catch that class when an
application wants one stable boundary, or catch a focused category when it can
offer a more specific recovery path::

  from pdfreader import PDFDocument
  from pdfreader.exceptions import (
      EncryptionException, FilterException, NavigationException,
      ParseException, PDFException, ResourceException,
  )

  try:
      with open("document.pdf", "rb") as stream:
          document = PDFDocument(stream)
          page = document.page(1)
  except ParseException:
      print("The PDF structure is malformed or incomplete.")
  except EncryptionException:
      print("Check the password or encryption support.")
  except (FilterException, ResourceException, NavigationException):
      print("Inspect the page, resource, or stream operation.")
  except PDFException as error:
      print("Could not read the PDF: {}".format(error))

The focused categories are:

* :class:`~pdfreader.exceptions.ParseException` for PDF structure. The
  existing :class:`~pdfreader.exceptions.ParserException` remains the parser
  syntax exception, while :class:`~pdfreader.exceptions.EOFException` covers
  truncated input. ``EOFException`` is not a ``ParserException``. Up to
  pdfreader 0.2.0 it derived directly from ``Exception``; it is now a
  ``ParseException`` and therefore also a ``PDFException`` and a
  ``ValueError``. Code that wraps parsing in ``except ValueError`` now also
  catches truncated input, while ``except ParserException`` never did.
* :class:`~pdfreader.exceptions.ParserLimitError` is a ``ParserException`` raised
  when a per-document safety limit (:class:`pdfreader.SafetyLimits`) is reached,
  for example too many objects to scan or too long a cross-reference chain
  (:doc:`../safety-limits`). The parser never recovers from it.
* :class:`~pdfreader.exceptions.TokenNotFound` is a ``ParserException``
  subclass that is reserved: no code path raises it (the parser raised it
  for a missing header or ``startxref`` before an early refactor and now
  raises ``ParserException`` or ``EOFException`` there). It stays importable so
  existing ``except TokenNotFound`` clauses keep working; catch
  ``ParserException`` or ``ParseException`` to handle every parsing failure.
* :class:`~pdfreader.exceptions.BufferReadError` when a parser read runs past
  the start or end of the input, for example an empty or non-PDF file. It is a
  ``ParseException`` and remains a ``TypeError`` for compatibility.
* :class:`~pdfreader.exceptions.FilterException` for stream-filter failures.
  It remains a ``ValueError`` for compatibility with decoder failures.
  :class:`~pdfreader.exceptions.UnsupportedFilterError` also remains a
  ``NotImplementedError``, and :class:`~pdfreader.exceptions.InvalidFilterError`
  remains a ``TypeError``.
  :class:`~pdfreader.exceptions.FilterLimitError` reports a stream that would
  decode to more than ``pdfreader.filters.limits.MAX_DECODED_SIZE`` bytes
  (:ref:`compat-filter-limit`).
* :class:`~pdfreader.exceptions.EncryptionException` for unsupported
  encryption, authentication, or decryption. These exceptions remain
  ``ValueError`` or ``TypeError`` subclasses where the old API exposed those
  built-in types.
* :class:`~pdfreader.exceptions.NavigationException` for viewer navigation;
  :class:`~pdfreader.viewer.PageDoesNotExist` remains a ``ValueError``.
* :class:`~pdfreader.exceptions.ResourceException` for malformed page or form
  resource dictionaries.
* :class:`~pdfreader.exceptions.ExtractionException` for page-content
  interpretation. :class:`~pdfreader.UnknownGlyphError` also remains a
  ``UnicodeError``. :class:`~pdfreader.exceptions.ImageConversionError` is the
  subclass raised when an image cannot be converted to a Pillow image, for
  example for an ICC colour space with an unsupported number of components.
  :class:`~pdfreader.exceptions.AttachmentError` is the subclass raised when
  the bytes of an embedded file cannot be read (no embedded data, an
  undecodable stream), and :class:`~pdfreader.exceptions.AttachmentLimitError`
  when they are larger than the limit given (:doc:`../attachments`).
* :class:`~pdfreader.exceptions.PersistentIndexError` for
  :class:`~pdfreader.PersistentIndex` failures caused by the input or its
  environment (a PDF that changed while an index was built, a destination
  that would overwrite the PDF, exceeded size limits), with
  :class:`~pdfreader.exceptions.IndexFormatError` for malformed index data.
  Both remain ``ValueError`` subclasses, as the plain ``ValueError`` they
  replace. ``PersistentIndex.load`` never raises: an unusable sidecar is
  ignored and reported through ``last_load_status``.

Programming errors are not PDF errors
-------------------------------------

Calling the API incorrectly is not a property of the PDF, so it keeps the
built-in exceptions and is not a ``PDFException``: unknown extraction
categories and a ``start_page`` below 1 raise ``ValueError``, wrong argument
types raise ``TypeError``, a second active streaming iterator on one viewer
raises ``RuntimeError``, and saving a ``PersistentIndex`` with a document that
was not opened with it raises ``ValueError``. Fix the calling code rather than
catching these.

Malformed input is expected to surface as a ``PDFException``. A few
low-level failures on heavily corrupted files can still escape as built-in
``KeyError``, ``TypeError`` or ``IndexError``; the test
suite fuzzes truncated and byte-flipped sample PDFs and tracks these. Treat
them as bugs and report them.

Structured troubleshooting context
-----------------------------------

Every ``PDFException`` exposes a ``context`` dictionary and matching
attributes for the bounded fields that apply to the failure: ``page``,
``object_ref`` as a ``(number, generation)`` pair, ``operator``, ``filter``,
``resource``, and ``recovery_action``. The message is intended for people;
applications should route errors using the exception type and context rather
than parsing message text::

  try:
      viewer.render()
  except PDFException as error:
      print(error.context)
      if error.recovery_action:
          print(error.recovery_action)

The library does not put file paths, passwords, process state, or raw stream
bytes into these messages or context fields. When a lower-level decoder fails,
the original exception is available through normal Python exception chaining
as ``error.__cause__``.

.. autoclass:: pdfreader.exceptions.PDFException
.. autoclass:: pdfreader.exceptions.ParseException
.. autoclass:: pdfreader.exceptions.ParserException
.. autoclass:: pdfreader.exceptions.ParserLimitError
.. autoclass:: pdfreader.exceptions.TokenNotFound
.. autoclass:: pdfreader.exceptions.BufferReadError
.. autoclass:: pdfreader.exceptions.EOFException
.. autoclass:: pdfreader.exceptions.FilterException
.. autoclass:: pdfreader.exceptions.UnsupportedFilterError
.. autoclass:: pdfreader.exceptions.FilterLimitError
.. autoclass:: pdfreader.exceptions.InvalidFilterError
.. autoclass:: pdfreader.exceptions.EncryptionException
.. autoclass:: pdfreader.exceptions.UnsupportedEncryptionError
.. autoclass:: pdfreader.exceptions.InvalidPasswordError
.. autoclass:: pdfreader.exceptions.InvalidEncryptionObjectError
.. autoclass:: pdfreader.exceptions.NavigationException
.. autoclass:: pdfreader.exceptions.ResourceException
.. autoclass:: pdfreader.exceptions.ExtractionException
.. autoclass:: pdfreader.exceptions.ImageConversionError
.. autoclass:: pdfreader.exceptions.AttachmentError
.. autoclass:: pdfreader.exceptions.AttachmentLimitError
.. autoclass:: pdfreader.exceptions.PersistentIndexError
.. autoclass:: pdfreader.exceptions.IndexFormatError
