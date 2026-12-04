.. meta::
   :description: How to extract a font ToUnicode CMap from a PDF in Python with pdfreader, decode it, and save it. Tested example, with limits for fonts that have no CMap.
   :google-site-verification: JxOmE0CjwDilnJCbNX5DOrH78HKS6snrAxA1SGvyAzs
   :og:title: How to extract a font CMap from a PDF in Python
   :og:description: Use PDFDocument to locate, decode, inspect, and save a PDF font CMap.
   :og:site_name: pdfreader documentation
   :og:type: article

.. testsetup::

  from pdfreader import PDFDocument
  import os.path
  file_name = os.path.join(samples_dir, 'tutorial-example.pdf')


How to extract a font CMap (ToUnicode) from a PDF in Python
===========================================================

Problem: text extracted from a PDF has wrong or missing characters, and you
want to see the font's own character-to-Unicode table. Answer: read the font's
``ToUnicode`` stream and decode it with ``filtered``. The example below does
this and prints the result.

CMaps (character maps) map character codes to character identifiers or Unicode
values. PDF shares this format with PostScript.

Open the :download:`sample document <pdfs/tutorial-example.pdf>`:

.. doctest::

  >>> from pdfreader import PDFDocument
  >>> fd = open(file_name, "rb")
  >>> doc = PDFDocument(fd)

Select the third page:

.. doctest::

  >>> from itertools import islice
  >>> page = next(islice(doc.pages(), 2, 3))

Inspect the page's font resources:

  >>> page.Resources.Font
  {'R11': <IndirectReference:n=153,g=0>, ... 'R9': <IndirectReference:n=152,g=0>}
  >>> len(page.Resources.Font)
  9

The page has nine font resources. Because pdfreader resolves objects lazily,
these values begin as names and indirect references.

Resolve the font named ``R26``:

.. doctest::

  >>> font = page.Resources.Font['R26']
  >>> font.Subtype, bool(font.ToUnicode)
  ('Type1', True)

This is a PostScript Type 1 font whose ``ToUnicode`` entry references a CMap
stream:

.. doctest::

  >>> cmap = font.ToUnicode

The CMap is a :class:`~pdfreader.types.objects.StreamBasedObject` containing a
Flate-encoded stream:

.. doctest::

  >>> type(cmap)
  <class 'pdfreader.types.objects.StreamBasedObject'>
  >>> cmap.Filter
  'FlateDecode'

Decode it with :attr:`~pdfreader.types.objects.StreamBasedObject.filtered` and
write the resulting bytes:

.. doctest::

  >>> data = cmap.filtered
  >>> data
  b'/CIDInit /ProcSet findresource ... end\n'
  >>> with open("sample-cmap.txt", "wb") as f:
  ...     f.write(data)
  229

The example writes 229 bytes to ``sample-cmap.txt`` in the current directory.

Fonts without a ToUnicode CMap
------------------------------

``ToUnicode`` is optional. When a font has none, the attribute is ``None`` and
Unicode text can only be derived from the font's ``Encoding``, or not at all.
Check before reading:

.. doctest::

  >>> sorted(name for name, ref in page.Resources.Font.items() if ref.ToUnicode is None)
  ['R11', 'R13', 'R15', 'R17', 'R19', 'R30', 'R9']

For fonts whose mapping is missing or wrong, :doc:`../text-extraction` shows how
to add a document-local resolver. This page only reads the stored CMap; it
does not parse its ranges. See :doc:`index` for other tasks.
