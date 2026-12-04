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
  truncated input and remains a separate legacy type.
* :class:`~pdfreader.exceptions.BufferReadError` when a parser read runs past
  the start or end of the input, for example an empty or non-PDF file. It is a
  ``ParseException`` and remains a ``TypeError`` for compatibility.
* :class:`~pdfreader.exceptions.FilterException` for stream-filter failures.
  It remains a ``ValueError`` for compatibility with decoder failures.
  :class:`~pdfreader.exceptions.UnsupportedFilterError` also remains a
  ``NotImplementedError``, and :class:`~pdfreader.exceptions.InvalidFilterError`
  remains a ``TypeError``.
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
  ``UnicodeError``.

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
.. autoclass:: pdfreader.exceptions.BufferReadError
.. autoclass:: pdfreader.exceptions.EOFException
.. autoclass:: pdfreader.exceptions.FilterException
.. autoclass:: pdfreader.exceptions.UnsupportedFilterError
.. autoclass:: pdfreader.exceptions.InvalidFilterError
.. autoclass:: pdfreader.exceptions.EncryptionException
.. autoclass:: pdfreader.exceptions.UnsupportedEncryptionError
.. autoclass:: pdfreader.exceptions.InvalidPasswordError
.. autoclass:: pdfreader.exceptions.InvalidEncryptionObjectError
.. autoclass:: pdfreader.exceptions.NavigationException
.. autoclass:: pdfreader.exceptions.ResourceException
.. autoclass:: pdfreader.exceptions.ExtractionException
