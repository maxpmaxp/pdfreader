.. meta::
   :description: Extract image XObjects, inline images, and image masks from PDFs with SimplePDFViewer and Pillow.
   :google-site-verification: JxOmE0CjwDilnJCbNX5DOrH78HKS6snrAxA1SGvyAzs
   :og:title: Extract images and image masks from PDFs
   :og:description: Working examples for PDF image XObjects, inline images, masks, and Pillow conversion.
   :og:site_name: pdfreader documentation
   :og:type: article

.. testsetup::

  from pdfreader import PDFDocument, SimplePDFViewer
  import os.path
  file_name = os.path.join(samples_dir, 'example-image-xobject.pdf')
  pdf_file_name = os.path.join(samples_dir, 'tutorial-example.pdf')


Extract images and image masks from PDFs
========================================

The tutorial covers :ref:`tutorial-images`. This guide focuses on image
XObjects, the viewer's image collections, and image masks.

Extract an image XObject
------------------------

Open a sample document.

.. doctest::

  >>> from pdfreader import PDFDocument
  >>> fd = open(file_name, "rb")
  >>> doc = PDFDocument(fd)

The first page of the :download:`sample file
<pdfs/example-image-xobject.pdf>` contains a logo:

.. doctest::

 >>> page = next(doc.pages())

Inspect the page's XObject resources:

.. doctest::

  >>> page.Resources.XObject
  {'img0': <IndirectReference:n=11,g=0>}

``img0`` is an indirect reference to object 11, generation 0. Resolve it by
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

Open the :download:`tutorial sample <pdfs/tutorial-example.pdf>` and inspect its
inline images:

.. doctest::

  >>> from pdfreader import SimplePDFViewer
  >>> fd = open(pdf_file_name, "rb")
  >>> viewer = SimplePDFViewer(fd)

Use the ``ImageMask`` attribute to distinguish masks from other images. Select
the first mask on page five:

.. doctest::

  >>> viewer.navigate(5)
  >>> viewer.render()
  >>> inline_images = viewer.canvas.inline_images
  >>> image_mask = next(img for img in inline_images if img.ImageMask)

Convert it to a Pillow image and save it:

.. doctest::

  >>> pil_img = image_mask.to_Pillow()
  >>> pil_img.save("mask.png")

.. image:: img/example-image-mask.png


Useful links
------------

The PDF 1.7 specification defines the complete image dictionaries:
  - `Image (sec. 8.9.5) <https://opensource.adobe.com/dc-acrobat-sdk-docs/standards/pdfstandards/pdf/PDF32000_2008.pdf#page=206>`_
  - `InlineImage (sec. 8.9.7) <https://opensource.adobe.com/dc-acrobat-sdk-docs/standards/pdfstandards/pdf/PDF32000_2008.pdf#page=214>`_
