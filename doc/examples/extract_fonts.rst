.. meta::
   :description: How to extract an embedded font from a PDF in Python with pdfreader: find the font file stream, decode it, and save it. Tested example with limits.
   :google-site-verification: JxOmE0CjwDilnJCbNX5DOrH78HKS6snrAxA1SGvyAzs
   :og:title: How to extract an embedded font from a PDF in Python
   :og:description: Use PDFDocument to locate an embedded font stream and save its decoded data.
   :og:site_name: pdfreader documentation
   :og:type: article

.. testsetup::

  from pdfreader import PDFDocument
  import os.path
  file_name = os.path.join(samples_dir, 'lantern-lane-menu-fonts.pdf')

How to extract an embedded font from a PDF in Python
====================================================

Problem: you need the font program (for example a Type 1 file) that a PDF
embeds. Answer: find the font in the page resources, follow
``FontDescriptor`` to its ``FontFile`` stream, and write ``filtered`` to disk.
The steps below do exactly that and print the results.

A PDF can embed a font program under one of three keys of the
``FontDescriptor``: ``FontFile`` (Type 1), ``FontFile2`` (TrueType) or
``FontFile3`` (CFF and OpenType). The example uses ``FontFile``; check the
other two for other font types.

Open the :download:`sample document <pdfs/lantern-lane-menu-fonts.pdf>`:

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
  ('Type1', 'AAAAAA+LanternBlock', 'WinAnsiEncoding')

This is the PostScript Type 1 block-capital face used for the menu title. Its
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
  2055

The example writes 16,831 bytes to ``sample-font.type1``.

Not every font is embedded
--------------------------

A PDF may reference a font without including it, in which case the viewer
substitutes a font of its own. In the same sample, ``TT0`` is a TrueType font
whose descriptor has none of the three font-file keys:

.. doctest::

  >>> descriptor = page.Resources.Font['TT0'].FontDescriptor
  >>> descriptor.FontFile, descriptor.FontFile2, descriptor.FontFile3
  (None, None, None)

Missing attributes return ``None``, so test for ``None`` before reading
``filtered``.

Limits
------

The saved bytes are the raw font program as stored in the PDF. Subset fonts
(names like ``AAAAAA+LanternBlock``) contain only the glyphs used in the
document, and the file is not wrapped as an installable ``.ttf`` or ``.otf``.
Use a font tool to inspect or convert it. For the character-to-Unicode map of a
font, see :doc:`extract_cmap`; for text with unreadable characters, see
:doc:`../text-extraction`. Other tasks are listed in :doc:`index`.
