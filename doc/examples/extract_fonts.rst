.. meta::
   :description: Locate and save an embedded font stream from a PDF with PDFDocument.
   :google-site-verification: JxOmE0CjwDilnJCbNX5DOrH78HKS6snrAxA1SGvyAzs
   :og:title: Extract an embedded font from a PDF
   :og:description: Use PDFDocument to locate an embedded font stream and save its decoded data.
   :og:site_name: pdfreader documentation
   :og:type: article

.. testsetup::

  from pdfreader import PDFDocument
  import os.path
  file_name = os.path.join(samples_dir, 'example-font.pdf')

Extract an embedded font from a PDF
===================================

This example locates an embedded font stream and saves its decoded bytes.

Open the :download:`sample document <pdfs/example-font.pdf>`:

.. doctest::

  >>> from pdfreader import PDFDocument
  >>> fd = open(file_name, "rb")
  >>> doc = PDFDocument(fd)

Inspect the first page's font resources:

.. doctest::

  >>> page = next(doc.pages())
  >>> sorted(page.Resources.Font.keys())
  ['T1_0', 'T1_1', 'T1_2', 'TT0', 'TT1']

The page has five fonts. Because pdfreader resolves objects lazily, these
values begin as names and indirect references.

Resolve ``T1_0`` and inspect its PDF font properties:

.. doctest::

  >>> font = page.Resources.Font['T1_0']
  >>> font.Subtype, font.BaseFont, font.Encoding
  ('Type1', 'SCMYNU+TimesNewRomanPSMT', 'WinAnsiEncoding')

This is a PostScript Type 1 font based on Times New Roman. Its
``WinAnsiEncoding`` is closely related to Python's ``cp1252`` codec.

The font's ``FontDescriptor`` references the embedded font stream:

.. doctest::

  >>> font_file = font.FontDescriptor.FontFile

The file is a Flate-encoded :class:`~pdfreader.types.objects.StreamBasedObject`:

.. doctest::

  >>> type(font_file)
  <class 'pdfreader.types.objects.StreamBasedObject'>
  >>> font_file.Filter
  ['FlateDecode']

Decode it with :attr:`~pdfreader.types.objects.StreamBasedObject.filtered` and
write the bytes to a file:

.. doctest::

  >>> data = font_file.filtered
  >>> with open("sample-font.type1", "wb") as f:
  ...     f.write(data)
  16831

The example writes 16,831 bytes to ``sample-font.type1``.
