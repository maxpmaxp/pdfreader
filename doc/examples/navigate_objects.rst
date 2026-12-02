.. meta::
   :description: Browse raw PDF objects and locate objects by number and generation with PDFDocument.
   :google-site-verification: JxOmE0CjwDilnJCbNX5DOrH78HKS6snrAxA1SGvyAzs
   :og:title: Browse and locate raw PDF objects
   :og:description: Use PDFDocument for direct object access and lookup by object number and generation.
   :og:site_name: pdfreader documentation
   :og:type: article


.. testsetup::

  import os.path
  from pdfreader import PDFDocument
  file_name = os.path.join(samples_dir, 'tutorial-example.pdf')


Browse raw PDF objects
======================

Use :class:`~pdfreader.document.PDFDocument` when you need raw PDF objects or
must locate an object by its number and generation.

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

Access array objects by index:

.. doctest::

  >>> first_page = pages_tree_root.Kids[0]
  >>> first_page.Type
  'Page'
  >>> first_page.Contents.Length
  3890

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
  18428
  >>> decoded_content.startswith(b'BT\n0 0 0 rg\n/GS0 gs')
  True

Object resolution is lazy: pdfreader reads an object when it is first accessed.

Locate objects by number and generation
---------------------------------------

Indirect objects are identified by an object number and generation. Use these
values to locate an object:

.. doctest::

  >>> num, gen = 2, 0
  >>> raw_obj = doc.locate_object(num, gen)
  >>> obj = doc.build(raw_obj)
  >>> obj.Type
  'Catalog'
