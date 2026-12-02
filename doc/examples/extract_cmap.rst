.. meta::
   :description: Extract a font CMap from a PDF with PDFDocument and inspect or save its decoded mapping data.
   :google-site-verification: JxOmE0CjwDilnJCbNX5DOrH78HKS6snrAxA1SGvyAzs
   :og:title: Extract a font CMap from a PDF
   :og:description: Use PDFDocument to locate, decode, inspect, and save a PDF font CMap.
   :og:site_name: pdfreader documentation
   :og:type: article

.. testsetup::

  from pdfreader import PDFDocument
  import os.path
  file_name = os.path.join(samples_dir, 'tutorial-example.pdf')


Extract a font CMap from a PDF
==============================

This example extracts the ``ToUnicode`` CMap associated with a PDF font.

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
