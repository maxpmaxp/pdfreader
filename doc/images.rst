.. meta::
   :description: Extract images from a PDF in Python with pdfreader: image XObjects, inline images and masks, saved with Pillow. Lists the colour spaces and filters it supports.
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

Read this page to save the pictures embedded in a PDF, or to find out why one
of them comes out with wrong colours or fails to convert. pdfreader returns the
image objects stored in a PDF. It does not rasterize a page. A PDF holds images
in two forms:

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
``JPXDecode``                             file (JPEG 2000 needs a Pillow built
                                          with OpenJPEG; the wheels are).
                                          Filters before the last one, such
                                          as ``ASCIIHexDecode`` or
                                          ``FlateDecode``, are applied first.
Last filter ``CCITTFaxDecode``, or        Mode ``1`` (1 bit per pixel) built
``ImageMask`` true                        from the decoded data. The ``Decode``
                                          array ``[1 0]`` is applied here too.
                                          ``BitsPerComponent`` defaults to
                                          1 (masks may omit it).
``DeviceRGB``, ``RGB``, ``CalRGB``        Mode ``RGB``. Samples of 1, 2, 4
                                          and 8 bits are read and stretched
                                          to 0-255; 16-bit samples keep their
                                          high byte.
``DeviceCMYK``, ``CMYK``, ``CalCMYK``     Mode ``CMYK``, with the same sample
                                          depths.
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
                                          RGB or gray, also as an array such
                                          as ``[/CalRGB ...]``. A CMYK base converts
                                          without an error, but the palette is
                                          then CMYK values in a ``P`` image
                                          and converts to wrong RGB colours.
Any other name (``Separation``,           Mode ``P``. Colours are probably
``DeviceN``, ``Lab``)                     wrong; inspect the PDF attributes.
========================================  =====================================

Inline images may use the abbreviated names ``G``, ``RGB``, ``CMYK`` and ``I``,
also inside an array such as ``[/I /RGB 7 <...>]``, and the abbreviated filters
(``DCT``, ``CCF``, ``AHx`` and so on).

Other limits to know about:

* An image whose pixel buffer would exceed
  ``pdfreader.filters.limits.MAX_DECODED_SIZE`` (512 MiB by default,
  :ref:`compat-filter-limit`) is rejected with
  :class:`~pdfreader.exceptions.ImageConversionError` before the buffer is
  allocated. Gray and indexed samples of 1, 2 or 4 bits take a whole byte each
  once converted, and image masks and CCITT images are decoded bit by bit, so a
  small stream can describe a very large bitmap. A
  ``JBIG2Decode`` image is not decoded and is checked against the Pillow pixel
  limit instead.

* Gray, RGB and CMYK images honour 1, 2, 4, 8 and 16 bits per component;
  ``Indexed`` images 1, 2, 4 and 8. Rows of packed samples are padded to a whole
  byte. Another ``BitsPerComponent`` raises
  :class:`~pdfreader.exceptions.ImageConversionError`.
* A missing or non-integer ``Width`` or ``Height`` raises
  :class:`~pdfreader.exceptions.ImageConversionError` (an integral real number
  such as ``2.0`` is accepted), as does an ``Indexed`` colour space without a
  usable lookup table or with a base space that Pillow cannot use for a palette.
  JPEG data is the exception: its size comes from the JPEG file.
* A colour space given as an array is read as ``[name, base, hival, lookup]``
  for ``Indexed`` and by component count for ``ICCBased``; other array colour
  spaces are treated by their family name, as in the last row of the table.
* If the decoded data is shorter or longer than the size implied by the
  width, height and mode, the converter pads with zeros or truncates instead
  of raising (short ``JBIG2Decode`` data is the exception: it is not decoded, so
  it cannot be padded and raises
  :class:`~pdfreader.exceptions.ImageConversionError`). A damaged image can therefore convert to a visibly broken
  picture without an error; for example a Flate stream that cannot be
  inflated becomes an all-zero picture (the filter logs
  :ref:`a warning <malformed-logging>`).
* ``Decode`` arrays are applied to gray images and to masks and CCITT images,
  and only the inverting ``[1 0]`` form. Other ranges, other colour spaces,
  Indexed images and JPEG data are not affected.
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

The sample :download:`little-heron-lighthouse-images.pdf
<examples/pdfs/little-heron-lighthouse-images.pdf>` has one image of each main
kind: two palette images, an RGB image, a gray image, a stencil mask and a JPEG
photo. This prints the stored colour space and filter next to the Pillow mode:

.. doctest::

  >>> heron = os.path.join(samples_dir, 'little-heron-lighthouse-images.pdf')
  >>> with open(heron, "rb") as fd:
  ...     viewer = SimplePDFViewer(fd)
  ...     viewer.render()
  ...     for name, image in sorted(viewer.canvas.images.items()):
  ...         cs = image.ColorSpace
  ...         cs = cs[0] if isinstance(cs, list) else cs
  ...         pil_image = image.to_Pillow()
  ...         print(name, image.Filter, cs, pil_image.mode, pil_image.size)
  img0 ['FlateDecode'] Indexed P (148, 200)
  img1 FlateDecode DeviceRGB RGB (96, 64)
  img2 FlateDecode DeviceGray L (64, 64)
  img3 None None 1 (64, 64)
  img4 DCTDecode DeviceRGB RGB (48, 48)
  img5 FlateDecode Indexed P (16, 16)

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

:class:`~pdfreader.exceptions.ImageConversionError`
  Raised by ``to_Pillow()`` for an ``ICCBased`` colour space whose profile
  declares a component count other than 1, 3 or 4 (or none). It is an
  :class:`~pdfreader.exceptions.ExtractionException`, so ``except
  PDFException`` covers it. Read ``image.filtered`` and decode the samples
  yourself.

Pillow raises ``UnidentifiedImageError`` or ``OSError``
  Pillow could not read a ``DCTDecode`` or ``JPXDecode`` stream, for example
  because the stream is damaged or uses a JPEG variant Pillow does not support.

:class:`~pdfreader.exceptions.FilterException`
  A stream filter failed: a ``CCITTFaxDecode`` stream that is invalid or over
  the size limits, or an earlier filter of a JPEG chain. An unknown filter name
  raises :class:`~pdfreader.exceptions.UnsupportedFilterError`
  (:doc:`pdf-compatibility`). Note that ``image.filtered`` of a ``DCTDecode``
  image is the raw pixel data, not the JPEG file, and that of a ``JPXDecode``
  or ``JBIG2Decode`` image is the still-encoded stream.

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
