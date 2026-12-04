.. meta::
   :description: How to read the raw objects of a PDF in Python with pdfreader: catalog, page tree, streams, and lookup by object number and generation. Tested examples.
   :google-site-verification: JxOmE0CjwDilnJCbNX5DOrH78HKS6snrAxA1SGvyAzs
   :og:title: How to read raw PDF objects in Python (catalog, pages, streams)
   :og:description: Use PDFDocument for direct object access and lookup by object number and generation.
   :og:site_name: pdfreader documentation
   :og:type: article


.. testsetup::

  import os.path
  from pdfreader import PDFDocument
  file_name = os.path.join(samples_dir, 'library-annual-report.pdf')


How to read raw PDF objects in Python
=====================================

Use :class:`~pdfreader.document.PDFDocument` when you need the objects a PDF
is built from: the catalog, the page tree, dictionaries, streams, and objects
identified by number and generation. The shortest answer:

.. doctest::

  >>> with open(file_name, "rb") as fd:
  ...     doc = PDFDocument(fd)
  ...     page = doc.page(1)
  ...     print(doc.root.Type, page.Type, len(list(doc.pages())))
  Catalog Page 12

Dictionary keys are attributes, objects load on first access, and
``doc.pages()`` iterates every page. Read this page's sections for streams and
lookup by object number. For decoded page content instead of raw objects, use
:doc:`document_vs_viewer`.

Access document objects
-----------------------

Open the sample from :ref:`tutorial-document-catalog` and read its catalog:

.. doctest::

  >>> from pdfreader import PDFDocument
  >>> fd = open(file_name, "rb")
  >>> doc = PDFDocument(fd)
  >>> catalog = doc.root

PDF dictionary keys are exposed as Python attributes. Their definitions and
allowed values are documented in the `PDF 1.7 specification
<https://opensource.adobe.com/dc-acrobat-sdk-docs/standards/pdfstandards/pdf/PDF32000_2008.pdf>`_.

.. doctest::

  >>> catalog.Type
  'Catalog'
  >>> catalog.Metadata.Type
  'Metadata'
  >>> catalog.Metadata.Subtype
  'XML'
  >>> pages_tree_root = catalog.Pages
  >>> pages_tree_root.Type
  'Pages'


Attribute names are case-sensitive. Missing attributes return ``None``:

.. doctest::

  >>> catalog.type is None
  True
  >>> catalog.Metadata.subType is None
  True
  >>> catalog.Metadata.UnkNown_AttriBute is None
  True

Access array objects by index. This sample has a nested page tree: the root's
first kid is another ``Pages`` node, and its first kid is the first page:

.. doctest::

  >>> pages_tree_root.Kids[0].Type
  'Pages'
  >>> first_page = pages_tree_root.Kids[0].Kids[0]
  >>> first_page.Type
  'Page'
  >>> first_page.Contents.Length
  471

For a stream object, ``stream`` contains the encoded bytes:

.. doctest::

  >>> raw_data = first_page.Contents.stream
  >>> first_page.Contents.Length == len(raw_data)
  True
  >>> first_page.Contents.Filter
  'FlateDecode'

The ``filtered`` property contains the decoded bytes:

.. doctest::

  >>> decoded_content = first_page.Contents.filtered
  >>> len(decoded_content)
  893
  >>> decoded_content.startswith(b'BT /F4 30 Tf')
  True

Object resolution is lazy: pdfreader reads an object when it is first accessed.

Locate objects by number and generation
---------------------------------------

Indirect objects are identified by an object number and generation. Use these
values to locate an object:

.. doctest::

  >>> num, gen = 52, 0
  >>> raw_obj = doc.locate_object(num, gen)
  >>> obj = doc.build(raw_obj)
  >>> obj.Type
  'Catalog'

Look up an object that does not exist
-------------------------------------

``locate_object`` does not raise for an unknown object number. It logs an
error and returns ``None``, so check the result:

.. doctest::

  >>> doc.locate_object(99999, 0) is None
  True

Common errors
-------------

``IndexError`` from ``doc.page(n)``
  The page number is out of range. Pages are numbered from 1.

Attribute is ``None``
  PDF names are case-sensitive and many keys are optional; a misspelled key
  also returns ``None`` instead of raising.

Garbage or truncated input
  Non-PDF bytes raise at ``PDFDocument(...)`` time. Random bytes raise
  ``ParserException`` ("No PDF header found") and truncated or empty input
  raises ``BufferReadError`` or ``ParserException``; all derive from
  :class:`~pdfreader.exceptions.PDFException`. A file opened in text mode
  raises ``TypeError``: always open with ``"rb"``. For the
  exception hierarchy and recovery notes, see :doc:`../malformed-pdfs`. For
  encrypted files, pass ``password=...``; a missing password raises
  ``InvalidPasswordError``.

See :doc:`index` for other tasks.
