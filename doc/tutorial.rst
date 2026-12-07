.. meta::
   :description: Python PDF extraction tutorial: open a file, inspect objects, extract text and images, handle custom fonts, or tune large-document caches.
   :google-site-verification: JxOmE0CjwDilnJCbNX5DOrH78HKS6snrAxA1SGvyAzs
   :og:title: pdfreader quickstart and tutorial
   :og:description: Learn the PDFDocument, SimplePDFViewer, and SimpleCanvas workflow with executable examples.
   :og:site_name: pdfreader documentation
   :og:type: article

Extract PDF content: quickstart and tutorial
============================================

.. testsetup::

  from pdfreader import PDFDocument
  import os.path
  file_name = os.path.join(samples_dir, 'library-annual-report.pdf')
  protected_file_name = os.path.join(samples_dir, 'encrypted-board-memo.pdf')
  annotations_file_name = os.path.join(samples_dir, 'annotated-garden-notice.pdf')


This guide uses a :download:`sample PDF <examples/pdfs/library-annual-report.pdf>`
to show two workflows: inspect PDF structure with
:class:`~pdfreader.document.PDFDocument`, or interpret page content with
:class:`~pdfreader.viewer.SimplePDFViewer` and read the resulting
:class:`~pdfreader.viewer.SimpleCanvas`.

Quickstart: extract text from one page
--------------------------------------

Install pdfreader as described in :doc:`installation`, open the file in binary
mode, render a page, and read decoded string fragments from the canvas:

.. doctest::

  >>> from pdfreader import SimplePDFViewer
  >>> with open(file_name, "rb") as stream:
  ...     viewer = SimplePDFViewer(stream)
  ...     viewer.navigate(1)
  ...     viewer.render()
  ...     text = "".join(viewer.canvas.strings)
  >>> text.strip()[:28]
  'Alderbrook Community Library'

Here ``file_name`` is the path to the sample PDF; use your own path.
``viewer.navigate(1)`` selects the first page and ``viewer.render()``
interprets it. Moving to another page resets ``viewer.canvas``.

The viewer does not reconstruct visual paragraphs, columns, or tables. The
strings appear in PDF content-stream order. For lower-level object access or
layout-aware extraction, read :doc:`examples/document_vs_viewer`. If characters
are missing or incorrect because the PDF lacks a reliable Unicode mapping,
continue with :doc:`text-extraction`.

Core concepts
-------------

``PDFDocument``
  Parses file and document structure lazily. It exposes the catalog, page tree,
  indirect objects, metadata, and streams.

``SimplePDFViewer``
  Uses PDFDocument to navigate and interprets the drawing and text operators
  for the selected page.

``SimpleCanvas``
  Receives one rendered page's decoded strings, grouped strings, text content,
  images, inline images, and forms. Moving to another page resets the canvas.

Check the imports
-----------------

The main classes are available from the top-level package:

.. doctest::

  >>> import pdfreader
  >>> from pdfreader import PDFDocument, SimplePDFViewer


Open a PDFDocument
------------------

If you only need decoded page content, skip to :ref:`tutorial-content`.

Create a :class:`~pdfreader.document.PDFDocument` from a binary file:

.. doctest::

  >>> fd = open(file_name, "rb")
  >>> doc = PDFDocument(fd)

pdfreader resolves PDF objects lazily, so keep the file open while using the
document. ``doc.close()`` (or ``with PDFDocument(fd) as doc:``) releases the
document's own resources but does not close the file object you passed in.

A binary file-like object also works. This example copies the file into memory:

.. doctest::

  >>> from io import BytesIO
  >>> with open(file_name, "rb") as f:
  ...     stream = BytesIO(f.read())
  >>> doc2 = PDFDocument(stream)

Read the PDF version and document metadata:

.. doctest::

  >>> doc.header.version
  '1.6'
  >>> doc.metadata
  {'Title': 'Alderbrook Community Library Annual Report 2025', ... 'Producer': 'pdfreader example generator', ...}


Next, inspect the document catalog and page tree.

.. _tutorial-document-catalog:

Access the document catalog
---------------------------

The :class:`~pdfreader.types.objects.Catalog`, also called the document root,
links to the page tree, outlines, layout information, metadata, and other
document-level objects.

.. doctest::

  >>> doc.root.Type
  'Catalog'
  >>> doc.root.Metadata.Subtype
  'XML'
  >>> doc.root.Outlines.First['Title']
  b'Cover'


For the complete list of catalog entries, see PDF 1.7
`section 7.7.2 <https://opensource.adobe.com/dc-acrobat-sdk-docs/standards/pdfstandards/pdf/PDF32000_2008.pdf#page=73>`_


Iterate through document pages
------------------------------

:meth:`~pdfreader.document.PDFDocument.pages` yields
:class:`~pdfreader.types.objects.Page` instances one at a time.

.. doctest::

  >>> page_one = next(doc.pages())

Materialize the generator when the complete page list is useful:

.. doctest::

  >>> all_pages = [p for p in doc.pages()]
  >>> len(all_pages)
  12

Use :meth:`~pdfreader.document.PDFDocument.page` for one-based random access.
The document progressively indexes the page tree, so later lookups reuse pages
and paths already discovered:

.. doctest::

  >>> page_six = doc.page(6)
  >>> page_five = doc.page(5)

An out-of-range number raises :class:`IndexError` (the viewer's
:meth:`~pdfreader.viewer.SimplePDFViewer.navigate` raises
:class:`~pdfreader.PageDoesNotExist` instead). If application code mutates
``Pages`` or ``Kids`` in place, call
:meth:`~pdfreader.document.PDFDocument.invalidate_page_tree` before starting a
new lookup or page iterator. The same explicit invalidation applies when
replacing the document's page-tree root.

PDF page numbers are conventionally one-based, while Python list indexes are
zero-based. The eighth page is therefore at index 7:

.. doctest::

  >>> page_eight = all_pages[7]

Page objects expose their PDF dictionary entries as attributes:

.. doctest::

  >>> page_six.Annots[0].Subj
  b'Text Box'

The page's ``Parent`` is a :class:`~pdfreader.types.objects.PageTreeNode`.
Its ``Kids`` contain the child page or page-tree objects:

.. doctest::

  >>> page_six.Parent.Type
  'Pages'
  >>> page_six.Parent.Count
  4
  >>> len(page_six.Parent.Kids)
  4

This sample has a three-level page tree: the root node has two children, and
one of those has a nested node that holds pages 6 to 9. Page attributes may be
inherited from ancestors. The page size is stored once, on the root node, so
the page itself has no ``MediaBox`` of its own:

.. doctest::

  >>> page_six.MediaBox is None
  True
  >>> page_six.Parent.Parent.Parent.MediaBox
  [0, 0, 612, 792]

For the complete Page and Pages dictionaries, see PDF 1.7
`sections 7.7.3.2-7.7.3.3 <https://opensource.adobe.com/dc-acrobat-sdk-docs/standards/pdfstandards/pdf/PDF32000_2008.pdf#page=76>`_

.. _tutorial-content:

Render and extract page content
-------------------------------

:class:`~pdfreader.document.PDFDocument` exposes raw structure but does not
interpret page content operators. :class:`~pdfreader.viewer.SimplePDFViewer`
adds that interpretation and writes each rendered page to a
:class:`~pdfreader.viewer.SimpleCanvas`.

.. doctest::

  >>> fd = open(file_name, "rb")
  >>> viewer = SimplePDFViewer(fd)

Document metadata is also available from the viewer:

.. doctest::

  >>> viewer.metadata
  {'Title': 'Alderbrook Community Library Annual Report 2025', ... 'Producer': 'pdfreader example generator', ...}


Iterating over the viewer renders from its current page through the final page
and yields a canvas copy for each one. A newly constructed viewer starts on
page one, so this loop processes the complete document:

.. doctest::

  >>> for canvas in viewer:
  ...     page_images = canvas.images
  ...     page_forms = canvas.forms
  ...     page_text = canvas.text_content
  ...     page_inline_images = canvas.inline_images
  ...     page_strings = canvas.strings
  >>>

After the loop the viewer stays on the last page. To process one page, select its one-based page number with
:meth:`~pdfreader.viewer.SimplePDFViewer.navigate`, then call
:meth:`~pdfreader.viewer.SimplePDFViewer.render`:

.. doctest::

  >>> viewer.navigate(8)
  >>> viewer.render()
  >>> page_8_canvas = viewer.canvas

The canvas exposes:

* image XObjects in ``images``;
* inline images from ``BI``/``ID``/``EI`` operators in ``inline_images``;
* form XObjects (reusable drawing streams; interactive AcroForm fields are
  read with :doc:`forms`) in ``forms``, as nested canvases by resource name;
* decoded string fragments in ``strings`` and text-operation groups in
  ``grouped_strings``; and
* decoded strings alongside PDF operators in ``text_content``.

.. _tutorial-images:

Extract page images
-------------------

PDF pages can contain two image representations:

* image XObjects; and
* inline images embedded between ``BI`` and ``EI`` operators.

They are represented by :class:`~pdfreader.types.objects.Image` and
:class:`~pdfreader.types.content.InlineImage`, respectively.

The eighth page of the :download:`sample PDF
<examples/pdfs/library-annual-report.pdf>` contains a scanned pledge form as an inline image. It is
available from :attr:`~pdfreader.viewer.SimpleCanvas.inline_images`:

.. doctest::

  >>> len(viewer.canvas.inline_images)
  1
  >>> fax_image = viewer.canvas.inline_images[0]
  >>> fax_image.Filter
  ['A85', 'CCF']
  >>> fax_image.Width, fax_image.Height
  (408, 528)

Convert the extracted object to a `Pillow image
<https://pillow.readthedocs.io/en/stable/reference/Image.html>`_ and save it:

.. doctest::

  >>> pil_image = fax_image.to_Pillow()
  >>> pil_image.save('fax-from-p8.png')

See the PDF 1.7 definitions for `Image objects (section 8.9.5)
<https://opensource.adobe.com/dc-acrobat-sdk-docs/standards/pdfstandards/pdf/PDF32000_2008.pdf#page=206>`_
and `inline images (section 8.9.7)
<https://opensource.adobe.com/dc-acrobat-sdk-docs/standards/pdfstandards/pdf/PDF32000_2008.pdf#page=214>`_.


.. _tutorial-texts:

Extract text representations
----------------------------

Text is available through :attr:`~pdfreader.viewer.SimpleCanvas.strings`,
:attr:`~pdfreader.viewer.SimpleCanvas.grouped_strings`, and
:attr:`~pdfreader.viewer.SimpleCanvas.text_content`.

Let's go to the previous page (:download:`#7 <examples/pdfs/library-annual-report.pdf>`) and extract some data.

.. doctest::

  >>> viewer.prev()


Navigating to another page resets the canvas:

.. doctest::

  >>> viewer.canvas.inline_images == []
  True

Render the page before reading its text:

* :attr:`~pdfreader.viewer.SimpleCanvas.strings` contains decoded fragments in
  content-stream order.
* :attr:`~pdfreader.viewer.SimpleCanvas.grouped_strings` groups decoded text by
  each ``Tj`` or ``TJ`` text-showing operator. Numeric positioning adjustments
  in ``TJ`` arrays do not insert spaces; use coordinates and font metrics when
  layout-aware spacing is required.
* :attr:`~pdfreader.viewer.SimpleCanvas.text_content` preserves decoded strings
  alongside the original PDF content operators.

.. doctest::

  >>> viewer.render()
  >>> viewer.canvas.strings[:14]
  ['C', 'O', 'L', 'L', 'E', 'C', 'T', 'I', 'O', 'N', 'S', ' ', 'A', 'T']

The heading of this page is letter-spaced, so each of its characters is a
separate string fragment.

Now render the :download:`first page <examples/pdfs/library-annual-report.pdf>`:

.. doctest::

  >>> viewer.navigate(1)
  >>> viewer.render()
  >>> viewer.canvas.strings
  ['A', 'lderbrook Community Library', 'Annual Report 2025', ... 'Questions about this report: reports@example.org, 555-0100.']

The decoded content stream is also available:

.. doctest::

  >>> viewer.canvas.text_content
  '\n BT\n/F4 30 Tf\n72 640 Td... Q'


Write that content to a text file for inspection:

.. doctest::

  >>> with open("tutorial-sample-content-stream-p1.txt", "w", encoding="utf-8") as f:
  ...     f.write(viewer.canvas.text_content)
  918


pdfreader decodes the streams, character encodings, CMaps, and fonts needed for
these text representations. It does not infer higher-level visual layout.
Use :doc:`text-extraction` to collect structured unknown-glyph diagnostics or
add a document-local custom font mapping without changing global behavior.


Extract hyperlinks and annotations
----------------------------------

Open the :download:`annotation sample <examples/pdfs/annotated-garden-notice.pdf>`:

.. doctest::

  >>> fd = open(annotations_file_name, "rb")
  >>> viewer = SimplePDFViewer(fd)
  >>> viewer.navigate(1)
  >>> viewer.render()

Unlike HTML links, PDF links are annotations associated with rectangular page
regions. Their URLs are not part of the decoded page text:

.. doctest::

  >>> plain_text = "".join(viewer.canvas.strings)
  >>> "http" in plain_text
  False

Links are available in :class:`~pdfreader.types.objects.Page` annotations
(see `12.5 Annotations <https://opensource.adobe.com/dc-acrobat-sdk-docs/standards/pdfstandards/pdf/PDF32000_2008.pdf#page=389>`_),
which describe interactive page regions.

Annotations for the current page are stored on
:attr:`~pdfreader.viewer.SimpleCanvas.annotations`, together with the other
page-dependent content. Pages without annotations expose ``None``.
The sample document has three annotations:

.. doctest::

  >>> len(viewer.canvas.annotations)
  3

The deprecated ``viewer.annotations`` property remains a compatibility alias
throughout the 0.3.x release series. Reading it emits a
:class:`DeprecationWarning`:

.. doctest::

  >>> import warnings
  >>> with warnings.catch_warnings(record=True) as caught:
  ...     warnings.simplefilter("always")
  ...     alias = viewer.annotations
  >>> alias is viewer.canvas.annotations
  True
  >>> caught[0].category.__name__
  'DeprecationWarning'

Hyperlink annotations have a ``Subtype`` of ``Link``. Extract their URIs:

.. doctest::

  >>> links = [annot.A.URI for annot in viewer.canvas.annotations
  ...          if annot.Subtype == 'Link']
  >>> links
  [b'http://www.example.org/marrowfield', b'http://example.com', b'mailto:plots@example.org']


Open an encrypted PDF
---------------------

Pass the password, as a ``str`` or ``bytes``, when creating
:class:`~pdfreader.document.PDFDocument` or
:class:`~pdfreader.viewer.SimplePDFViewer`. Standard-handler revisions 2 to 6
open; other revisions raise :class:`~pdfreader.exceptions.UnsupportedEncryptionError`.

This :download:`encrypted sample <examples/pdfs/encrypted-board-memo.pdf>`
is a short, fictional board memo protected with AES-128. It uses the password
``qwerty``. The viewer returns the text in many small fragments, which the
example joins without separators:

.. doctest::

   >>> fd = open(protected_file_name, "rb")
   >>> viewer = SimplePDFViewer(fd, password="qwerty")
   >>> viewer.render()
   >>> text = "".join(viewer.canvas.strings)
   >>> text[:41]
   'Harbourlight Community Garden Cooperative'
   >>> text[-10:]
   'by Friday.'

The same password works with :class:`~pdfreader.document.PDFDocument`:

.. doctest::

   >>> fd = open(protected_file_name, "rb")
   >>> doc = PDFDocument(fd, password="qwerty")
   >>> page_one = next(doc.pages())
   >>> page_one.Contents
   <Stream:len=570,data=b'...'>


An incorrect password raises
:class:`~pdfreader.exceptions.InvalidPasswordError`:

.. doctest::

   >>> fd = open(protected_file_name, "rb")
   >>> doc = PDFDocument(fd, password="wrong password")
   Traceback (most recent call last):
   ...
   pdfreader.exceptions.InvalidPasswordError: The PDF password is incorrect or access is not permitted.

SimplePDFViewer reports the same focused error:

.. doctest::

   >>> fd = open(protected_file_name, "rb")
   >>> doc = SimplePDFViewer(fd, password="wrong password")
   Traceback (most recent call last):
   ...
   pdfreader.exceptions.InvalidPasswordError: The PDF password is incorrect or access is not permitted.

The PDF format also permits encrypted files protected by the default empty
password. pdfreader detects and decrypts supported files of this kind
automatically; no additional option is required.

Process large documents
-----------------------

Object lookup and page discovery are lazy, so requesting one page does not
materialize the complete document. The default caches remain unlimited for
backward compatibility and fast repeat access. For sequential extraction or a
long-running service, :doc:`large-files` explains opt-in cache limits,
statistics, explicit cache clearing, and reproducible performance measurement.
