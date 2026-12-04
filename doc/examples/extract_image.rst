.. meta::
   :description: How to extract images and image masks from a PDF in Python with pdfreader and save them with Pillow. Tested examples for XObjects and inline images.
   :google-site-verification: JxOmE0CjwDilnJCbNX5DOrH78HKS6snrAxA1SGvyAzs
   :og:title: How to extract images and image masks from a PDF in Python
   :og:description: Working examples for PDF image XObjects, inline images, masks, and Pillow conversion.
   :og:site_name: pdfreader documentation
   :og:type: article

.. testsetup::

  from pdfreader import PDFDocument, SimplePDFViewer
  import os.path
  file_name = os.path.join(samples_dir, 'little-heron-lighthouse-images.pdf')
  pdf_file_name = os.path.join(samples_dir, 'library-annual-report.pdf')


How to extract images and image masks from a PDF in Python
==========================================================

Problem: you have a PDF and want its embedded pictures as PNG or JPEG files.

Shortest answer: render the page and call ``to_Pillow()`` on each image.

.. doctest::

  >>> with open(file_name, "rb") as fd:
  ...     viewer = SimplePDFViewer(fd)
  ...     viewer.render()
  ...     for name, image in viewer.canvas.images.items():
  ...         pil_image = image.to_Pillow()
  ...         print(name, pil_image.mode, pil_image.size)
  img0 P (148, 200)
  img1 RGB (96, 64)
  img2 P (64, 64)
  img3 1 (64, 64)
  img4 RGB (48, 48)
  img5 P (16, 16)

The sample page holds six images: a palette logo (``img0``), an RGB badge
(``img1``), a ``DeviceGray`` chart (``img2``, mode ``P`` because of the
limit described in :doc:`../images`), a stencil mask (``img3``), a JPEG
photo (``img4``) and a tiny palette image with an inline lookup table
(``img5``).

The tutorial covers :ref:`tutorial-images`. This guide focuses on image
XObjects, the viewer's image collections, and image masks. Read
:doc:`../images` before relying on ``to_Pillow()`` for other files: it lists
the colour spaces and filters that are converted, and the cases (for example
``DeviceGray`` images and filter chains ending in ``DCTDecode``) that are not.

Extract an image XObject
------------------------

Open a sample document.

.. doctest::

  >>> from pdfreader import PDFDocument
  >>> fd = open(file_name, "rb")
  >>> doc = PDFDocument(fd)

The first page of the :download:`sample file
<pdfs/little-heron-lighthouse-images.pdf>` contains a logo:

.. doctest::

 >>> page = next(doc.pages())

Inspect the page's XObject resources:

.. doctest::

  >>> page.Resources.XObject
  {'img0': <IndirectReference:n=7,g=0>, 'img1': <IndirectReference:n=9,g=0>, 'img2': <IndirectReference:n=10,g=0>, 'img3': <IndirectReference:n=11,g=0>, 'img4': <IndirectReference:n=12,g=0>, 'img5': <IndirectReference:n=8,g=0>}

``img0`` is an indirect reference to object 7, generation 0. Resolve it by
accessing the dictionary entry:

.. doctest::

  >>> xobj = page.Resources.XObject['img0']

The resolved object exposes its PDF dictionary entries as attributes:

.. doctest::

  >>> xobj.Type, xobj.Subtype
  ('XObject', 'Image')

Convert it to a `Pillow image
<https://pillow.readthedocs.io/en/stable/reference/Image.html>`_ and save it:

.. doctest::

  >>> pil_image = xobj.to_Pillow()
  >>> pil_image.save("extract-logo.png")

.. image:: img/example-logo.png
   :alt: Red and white lighthouse logo extracted from the sample PDF and saved as PNG

The resulting ``pil_image`` supports normal Pillow operations such as
conversion, rotation, filtering, splitting, and merging.

Extract images with SimplePDFViewer
-----------------------------------

Use :class:`~pdfreader.viewer.SimplePDFViewer` when you want the top-level
images from a rendered page. Images inside form XObjects are stored on the
form's nested canvas instead:

.. doctest::

   >>> from pdfreader import SimplePDFViewer
   >>> fd = open(file_name, "rb")
   >>> viewer = SimplePDFViewer(fd)
   >>> viewer.render()

After rendering, the first page's images are on the canvas:

.. doctest::

   >>> all_page_images = viewer.canvas.images
   >>> all_page_inline_images = viewer.canvas.inline_images
   >>> img = all_page_images['img0']
   >>> img.Type, img.Subtype
   ('XObject', 'Image')

Convert any image with :meth:`~pdfreader.types.objects.Image.to_Pillow`.

Extract image masks
-------------------

An image mask is a special image that controls where another image or color is
painted. It may not appear as a standalone picture in a PDF viewer, but it is
available through the same image APIs.

Image masks have ``ImageMask`` set to true. The sample page paints one,
``img3``, in red. Select it from the canvas rendered above:

.. doctest::

  >>> image_mask = next(img for img in viewer.canvas.images.values() if img.ImageMask)

Convert it to a Pillow image and save it:

.. doctest::

  >>> pil_img = image_mask.to_Pillow()
  >>> pil_img.size
  (64, 64)
  >>> pil_img.save("mask.png")

Inline masks (``BI ... EI``) are listed in ``canvas.inline_images``;
the :download:`tutorial sample <pdfs/library-annual-report.pdf>` has some on
page five.

.. image:: img/example-image-mask.png
   :alt: Black and white diamond-shaped stencil mask extracted from the sample PDF


Common errors
-------------

``KeyError: 'img0'`` or an empty ``canvas.images``
  Resource names differ per file and per page, and the canvas is reset by
  ``navigate()``. Iterate ``canvas.images.items()`` instead of hard-coding a
  name, and call ``render()`` after ``navigate()``.

Wrong colours, or an exception from ``to_Pillow()``
  See the limits in :doc:`../images`.

Nothing to extract from a scanned PDF page
  If a page has no image, the scan may be inside a form XObject; see
  :doc:`extract_form_text` and :doc:`../images`.

Useful links
------------

The PDF 1.7 specification defines the complete image dictionaries:
  - `Image (sec. 8.9.5) <https://opensource.adobe.com/dc-acrobat-sdk-docs/standards/pdfstandards/pdf/PDF32000_2008.pdf#page=206>`_
  - `InlineImage (sec. 8.9.7) <https://opensource.adobe.com/dc-acrobat-sdk-docs/standards/pdfstandards/pdf/PDF32000_2008.pdf#page=214>`_
