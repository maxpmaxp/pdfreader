.. meta::
   :description: Extract images from a PDF in Python with pdfreader: image XObjects, inline images and masks, saved with Pillow. Includes the colour spaces and filters to_Pillow supports.
   :og:title: How to extract images from a PDF in Python with pdfreader
   :og:description: Save PDF image XObjects and inline images as PNG or JPEG with Pillow, and know which colour spaces and filters pdfreader converts.
   :og:site_name: pdfreader documentation
   :og:type: article

.. testsetup::

  import os.path
  from pdfreader import PDFDocument, SimplePDFViewer
  from pdfreader.viewer.resources import Resources
  service_desk = os.path.join(samples_dir, 'example-text-service-desk.pdf')
  tutorial = os.path.join(samples_dir, 'library-annual-report.pdf')

How to extract images from a PDF in Python with pdfreader
=========================================================

pdfreader returns the image objects stored in a PDF. It does not rasterize a
page. A PDF holds images in two forms:

* image XObjects, referenced by name from a page's resource dictionary; and
* inline images, embedded in the page content stream between ``BI``, ``ID``
  and ``EI`` operators.

Use :class:`~pdfreader.viewer.SimplePDFViewer` when you already work page by
page. Use :class:`~pdfreader.document.PDFDocument` to inspect resource
dictionaries directly. See :doc:`examples/document_vs_viewer` for the
difference, and :doc:`examples/extract_image` for more worked examples.

The shortest answer: save every top-level image on page 1
---------------------------------------------------------

The first page of the sample :download:`service desk summary
<examples/pdfs/example-text-service-desk.pdf>` has two image XObjects.

.. doctest::

  >>> with open(service_desk, "rb") as fd:
  ...     viewer = SimplePDFViewer(fd)
  ...     viewer.render()
  ...     for name, image in viewer.canvas.images.items():
  ...         pil_image = image.to_Pillow()
  ...         print(name, image.Filter, pil_image.mode, pil_image.size)
  ...         pil_image.save("page1-{}.png".format(name))
  Im1 FlateDecode RGB (200, 48)
  Im2 DCTDecode RGB (320, 180)

``viewer.canvas.images`` maps the resource name used on the page to an
:class:`~pdfreader.types.objects.Image`. ``viewer.canvas.inline_images`` is a
list of inline images (empty on this page). To process every page, iterate
the viewer or call :meth:`~pdfreader.viewer.SimplePDFViewer.navigate` and
:meth:`~pdfreader.viewer.SimplePDFViewer.render` for each page; the canvas is
reset on every navigation.

What ``to_Pillow()`` converts, and what it does not
---------------------------------------------------

:meth:`~pdfreader.types.objects.Image.to_Pillow` is a convenience converter,
not a full PDF image decoder. This is what the current code does (read from
``pdfreader/pillow.py``):

========================================  =====================================
Image                                     Result
========================================  =====================================
Last filter ``DCTDecode`` (``DCT``) or    Pillow opens the JPEG or JPEG 2000
``JPXDecode``                             file. Filters before the last one,
                                          such as ``ASCIIHexDecode`` or
                                          ``FlateDecode``, are applied first.
Filter ``CCITTFaxDecode``, or             Mode ``1`` (1 bit per pixel) built
``ImageMask`` true                        from the decoded data.
``DeviceRGB``, ``RGB``, ``CalRGB``        Mode ``RGB``.
``DeviceCMYK``, ``CMYK``, ``CalCMYK``     Mode ``CMYK``.
``DeviceGray``, ``G``, ``CalGray``        Mode ``L``. Samples of 1, 2, 4 and 8
(also the misspelt ``DeviceGrey`` and     bits are read and stretched to
``CalGrey``)                              0-255; 16-bit samples keep their
                                          high byte. ``Decode [1 0]`` inverts
                                          the picture.
``ICCBased``                              Chosen by component count ``N``: 1,
                                          3 or 4 map to gray, RGB or CMYK. The
                                          ICC profile itself is ignored.
``Indexed`` (``I`` in inline images)      Mode ``P`` with the palette from the
                                          lookup table, for 1, 2, 4 and 8 bits
                                          per index. The base space may be
                                          RGB or gray (CMYK palettes are not
                                          supported).
Any other name (``Separation``,           Mode ``P``. Colours are probably
``DeviceN``, ``Lab``)                     wrong; inspect the PDF attributes.
========================================  =====================================

Inline images may use the abbreviated names ``G``, ``RGB``, ``CMYK`` and ``I``,
also inside an array such as ``[/I /RGB 7 <...>]``, and the abbreviated filters
(``DCT``, ``CCF``, ``AHx`` and so on).

Other limits to know about:

* A colour space given as an array is read as ``[name, base, hival, lookup]``
  for ``Indexed`` and by component count for ``ICCBased``; other array colour
  spaces are treated by their family name, as in the last row of the table.
* If the decoded data is shorter or longer than the size implied by the
  width, height and mode, the converter pads with zeros or truncates instead
  of raising. A damaged image can therefore convert to a visibly broken
  picture without an error.
* ``Decode`` arrays are applied to gray images only, and only the inverting
  ``[1 0]`` form. They are not applied to other colour spaces or to JPEG data.
  ``SMask`` soft masks and ``Mask`` colour-key masks are not applied. A base
  image and its mask are separate objects.
* The size of a JPEG image is the size stored in the JPEG data. The
  ``Width`` and ``Height`` entries of the image dictionary are not compared with it.
* An Adobe CMYK JPEG stores inverted samples, and PDF producers add
  ``/Decode [1 0 1 0 1 0 1 0]`` so that consumers undo it. ``image.filtered``
  returns the stored samples, while ``to_Pillow()`` returns Pillow's ink
  values (the same result as when that ``Decode`` array is present). The
  ``Decode`` array itself is not read for JPEG images.
* The output is the image as stored. It is not composited with the page and
  is not clipped, rotated or scaled as drawn.

You can check the colour-space mapping yourself:

.. doctest::

  >>> from pdfreader.types.objects import Image
  >>> [Image.get_pil_colorspace(cs) for cs in ("DeviceRGB", "DeviceGrey", "DeviceGray")]
  ['RGB', 'L', 'L']

For the last rows of the table, read the raw attributes (``image.ColorSpace``,
``image.BitsPerComponent``, ``image.filtered``) and decode them with a library
that implements the colour space.

JPEG images with an earlier filter
----------------------------------

A PDF may chain filters, for example ``[/FlateDecode /DCTDecode]`` or
``[/ASCIIHexDecode /DCTDecode]``. ``to_Pillow()`` applies the filters before
the last ``DCTDecode`` or ``JPXDecode`` and opens the resulting JPEG data with
Pillow, so no special handling is needed. The repository samples contain only
single-filter JPEG images, so this page has no sample-based example for a chain.

Find images that are used only inside forms
-------------------------------------------

Form XObjects are rendered into nested canvases (``viewer.canvas.forms``) for
text, but the current ``FormViewer`` does not fill nested ``images``
collections for image ``Do`` operators. To list every image a page can reach,
including images used only inside forms, walk the resource dictionaries. The
page's own resources come from ``Resources.from_page``, which applies
resources inherited from the page tree:

.. doctest::

  >>> def image_xobjects(resources):
  ...     for name, xobject in resources.XObject.items():
  ...         if getattr(xobject, "Subtype", None) == "Image":
  ...             yield name, xobject
  ...         elif getattr(xobject, "Subtype", None) == "Form" and xobject.Resources:
  ...             yield from image_xobjects(Resources(**xobject.Resources))
  >>> with open(service_desk, "rb") as fd:
  ...     document = PDFDocument(fd)
  ...     page = document.page(1)
  ...     for name, image in image_xobjects(Resources.from_page(page)):
  ...         print(name, image.Width, image.Height)
  Im1 200 48
  Im2 320 180

The walk does not apply the form matrix, so it tells you which images exist,
not where they are drawn. The sample has no forms, so the form branch is not
exercised here.

Extract image masks and inline images
-------------------------------------

An image with ``ImageMask`` true is a stencil: it controls where a colour is
painted and may not look like a picture on its own. Inline images, including
masks, are in ``canvas.inline_images``. On page 5 of the :download:`tutorial
sample <examples/pdfs/library-annual-report.pdf>`:

.. doctest::

  >>> with open(tutorial, "rb") as fd:
  ...     viewer = SimplePDFViewer(fd)
  ...     viewer.navigate(5)
  ...     viewer.render()
  ...     masks = [img for img in viewer.canvas.inline_images if img.ImageMask]
  >>> [(m.Width, m.Height, m.to_Pillow().mode) for m in masks[-2:]]
  [(16, 16, '1'), (64, 48, '1')]

Common errors
-------------

Pillow raises ``UnidentifiedImageError`` or ``OSError``
  Pillow could not read a ``DCTDecode`` or ``JPXDecode`` stream, for example
  because the stream is damaged or uses a JPEG variant Pillow does not support.

Wrong colours but no error
  Compare ``image.ColorSpace`` with the table above. Unlisted colour spaces
  fall into mode ``P``.

``InvalidPasswordError``
  The file is encrypted and the password is missing or wrong. Pass
  ``password=...`` when opening the file; see :doc:`tutorial`. The exception is
  :class:`~pdfreader.exceptions.InvalidPasswordError`.

Related
-------

Pillow is a normal runtime dependency of pdfreader, so no extra install is
needed. This workflow does not provide OCR, page rendering or image editing.
For scanned pages, extract the page image and pass it to an OCR engine (the
pattern is in :doc:`examples/integration-recipes`). See also :doc:`faq` and
:doc:`examples/index`.
