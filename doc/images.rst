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
``DeviceRGB``, ``RGB``                    Mode ``RGB``. Samples of 1, 2, 4
                                          and 8 bits are read and stretched
                                          to 0-255; 16-bit samples keep their
                                          high byte.
``CalRGB``                                Converted to ``sRGB`` with the
                                          approximation of
                                          :ref:`image-cal-spaces` (mode
                                          ``RGB``). Without a usable
                                          ``WhitePoint``, ``Gamma`` or
                                          ``Matrix`` it is read as
                                          ``DeviceRGB``.
``DeviceCMYK``, ``CMYK``, ``CalCMYK``     Mode ``CMYK``, with the same sample
                                          depths. The image stays CMYK.
``DeviceGray``, ``G``                     Mode ``L``. Samples of 1, 2, 4 and 8
(also the misspelt ``DeviceGrey``)        bits are read and stretched to
                                          0-255; 16-bit samples keep their
                                          high byte.
``CalGray`` (``CalGrey``)                 Converted to gray with the
                                          approximation of
                                          :ref:`image-cal-spaces` (a palette
                                          image of mode ``P`` whose colours are
                                          gray). Without a usable
                                          ``WhitePoint`` or ``Gamma`` it is
                                          read as ``DeviceGray``.
``ICCBased``                              Chosen by component count ``N``: 1,
                                          3 or 4 map to gray, RGB or CMYK. The
                                          ICC profile is ignored (no colour
                                          management, see
                                          :ref:`image-cal-spaces`), but a
                                          ``Range`` that is not 0-1 is
                                          applied. An
                                          ``Alternate`` that is ``Lab`` with
                                          ``N`` 3 is honoured, any other
                                          alternate is ignored.
``Indexed`` (``I`` in inline images)      Mode ``P`` with an RGB palette, for
                                          1, 2, 4 and 8 bits per index. The
                                          base space may be any space but
                                          ``Indexed``: gray, RGB, CMYK, Lab,
                                          ``Separation``, ``DeviceN`` or
                                          ``ICCBased``, also as an array such
                                          as ``[/CalRGB ...]``. Every table
                                          entry is converted to RGB once.
``Separation``, ``DeviceN``               One component: mode ``P`` whose
                                          palette holds the colour of every
                                          tint. Several components: mode
                                          ``RGB``, colours are converted
                                          once while they stay in a cache. The tint transform
                                          takes the colour to the alternate
                                          space, which is converted to RGB
                                          (functions of types 0, 2, 3 and 4,
                                          see below). The colorant names are
                                          not interpreted: ``/None`` and
                                          ``/All`` use the tint transform.
``Lab``                                   Mode ``RGB``. The L\*a\*b\* values are
                                          converted with the formulas of ISO
                                          32000-1, 8.6.5.4, the white point is
                                          adapted to D50 and the result is
                                          sRGB.
``Pattern`` or an unknown name            :class:`~pdfreader.exceptions.ImageConversionError`.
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

* ``JBIG2Decode`` data is not decoded (pdfreader has no JBIG2 decoder, and
  Pillow has none), so ``to_Pillow()`` of a JBIG2 image does not give the
  picture and its ``/Decode`` array, which for JBIG2 would invert the bilevel
  output (``[1 0]``), has nothing to act on. Decode the stream with a JBIG2
  library and apply the array to its output yourself. Pillow and pdfreader
  cannot be asked to do it until a decoder exists.

* Gray, RGB, CMYK, ``Separation``, ``DeviceN`` and ``Lab`` images honour 1, 2, 4,
  8 and 16 bits per component (a 16-bit sample is used with its high byte);
  ``Indexed`` images 1, 2, 4 and 8. Rows of packed samples are padded to a whole
  byte. Another ``BitsPerComponent`` raises
  :class:`~pdfreader.exceptions.ImageConversionError`.
* A missing or non-integer ``Width`` or ``Height`` raises
  :class:`~pdfreader.exceptions.ImageConversionError` (an integral real number
  such as ``2.0`` is accepted), as does an ``Indexed`` colour space without a
  usable lookup table or with a base space that Pillow cannot use for a palette.
  JPEG data is the exception: its size comes from the JPEG file.
* A colour space given as an array is read by its family name; ``Indexed`` is
  ``[name, base, hival, lookup]``. A colour space that is a name of the page
  ``/Resources /ColorSpace`` dictionary can only belong to an inline image. An
  inline image from ``viewer.canvas.inline_images`` resolves it from the
  resources of the page or form that drew it (the document must still be open);
  for an image made by hand pass them with ``to_Pillow(resources=...)`` (a page
  ``Resources`` entry or ``viewer.resources``), which also overrides the
  resources of the viewer. Without any resources such an image raises
  :class:`~pdfreader.exceptions.ImageConversionError`, as do a missing
  ``ColorSpace`` and a colour space that cannot be read.
* DeviceCMYK is converted to RGB (for ``Separation``, ``DeviceN`` and ``Indexed``
  images, which are not left in CMYK) with the formula of ISO 32000-1, 10.3.5:
  ``red = 1 - min(1, cyan + black)``, and the same for green and blue.
  This is the formula of the standard, not a colour-managed conversion: it
  differs from Pillow's ``image.convert("RGB")`` of a CMYK image.
* Tint transform functions: sampled (type 0, multilinear interpolation, at most
  4 inputs), exponential (type 2), stitching (type 3) and PostScript calculator
  (type 4). The calculator has no loops and is bounded (4096 tokens, 100 stack
  entries, 32 nested blocks, 32-bit integers); an unsupported operator or an error while it runs
  raises :class:`~pdfreader.exceptions.ImageConversionError`. A ``DeviceN`` space has at most
  32 colorants.
* A sampled function with ``/Order 3`` (cubic spline interpolation) is evaluated with linear
  interpolation, like ``/Order 1``. ISO 32000-1, 7.10.2 names the spline but does not define it
  (end conditions, how it extends to several inputs), the other common readers interpolate
  linearly too, and both interpolations pass through the stored samples; a guess at the spline
  would not be more correct. The library logs a warning (logger ``pdfreader.colorspaces``) once for
  every distinct function with three or more samples in a dimension. A table of two samples
  per dimension is the same either way and logs nothing.
* A colour space of
  several components reuses the conversion of a colour while it is in a bounded cache,
  so an image with very many distinct colours takes time in proportion to their number, about a
  few microseconds each for a simple function.
* If the decoded data is shorter or longer than the size implied by the
  width, height and mode, the converter pads with zeros or truncates instead
  of raising (short ``JBIG2Decode`` data is the exception: it is not decoded, so
  it cannot be padded and raises
  :class:`~pdfreader.exceptions.ImageConversionError`). A damaged image can therefore convert to a visibly broken
  picture without an error; for example a Flate stream that cannot be
  inflated becomes an all-zero picture (the filter logs
  :ref:`a warning <malformed-logging>`).
* ``Decode`` arrays are applied to every image (ISO 32000-1, 8.9.5.2): sample
  ``v`` of a component becomes ``Dmin + v * (Dmax - Dmin) / (2^bits - 1)``.
  Gray, RGB, CMYK, JPEG, ``Separation``, ``DeviceN`` and ``Lab`` images are mapped
  per component (``Lab`` and ``Indexed`` have their own default arrays), an
  ``Indexed`` image maps the index and clamps it to ``hival``, masks and CCITT
  images honour ``[1 0]``. An absent array or the default one changes nothing.
  An array with the wrong number of entries or with something other than
  numbers raises :class:`~pdfreader.exceptions.ImageConversionError`. It is
  ignored for JPEG 2000 images. ``SMask`` soft masks and ``Mask`` colour-key
  masks are applied only on request, see :ref:`image-masks`.
* A JPEG image whose colour space is ``Separation``, ``DeviceN``, ``Lab`` or
  ``Indexed`` is converted like other data of that space; the number of JPEG
  components must match the colour space.
* CCITT rows are ``/Columns`` pixels wide (1728 by default). When ``Columns``
  is larger than ``Width`` the rows are cut to the width of the image; when it
  is smaller the missing part of the rows is undefined and the image raises
  :class:`~pdfreader.exceptions.ImageConversionError`.
* The size of a JPEG image is the size stored in the JPEG data. The
  ``Width`` and ``Height`` entries of the image dictionary are not compared with it.
* An Adobe CMYK JPEG stores inverted samples, and PDF producers add
  ``/Decode [1 0 1 0 1 0 1 0]`` so that consumers undo it. ``image.filtered``
  returns the stored samples, while ``to_Pillow()`` returns Pillow's ink
  values (the same result as when that ``Decode`` array is present). For a
  CMYK JPEG the default array and ``[1 0 1 0 1 0 1 0]`` leave Pillow's values as
  they are, any other array is applied to the stored samples. For gray and
  RGB JPEG images every ``Decode`` array is applied to the decoded samples.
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

When an image raises :class:`~pdfreader.exceptions.ImageConversionError`, read
the raw attributes (``image.ColorSpace``, ``image.BitsPerComponent``,
``image.filtered``) and decode them with a library that implements what the
error message names.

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

.. _image-cal-spaces:

CalGray, CalRGB and ICCBased
----------------------------

pdfreader does not colour-manage images. ``CalGray`` and ``CalRGB`` are
converted to sRGB with a small approximation (ISO 32000-1, 8.6.5.2 and 8.6.5.3),
``ICCBased`` stays on the path of its component count: converting through the
ICC profile itself would need a colour management engine (LittleCMS through
Pillow's ``ImageCms`` is optional there), which pdfreader does not depend on.

**CalGray.** The component ``A`` (limited to 0-1, after ``Decode``) gives the
luminance ``Y = A ** Gamma`` relative to the ``WhitePoint`` (``Gamma`` 1 when
missing). The gray is the sRGB encoding of that luminance, the same value for
red, green and blue::

    v = 12.92 * Y                       if Y <= 0.0031308
    v = 1.055 * Y ** (1 / 2.4) - 0.055  otherwise

so ``Gamma 1`` is the sRGB curve of the sample, and ``Gamma 2.2`` stays within
one level of the sample from sample 90 up and is darker by up to 9 levels
below it (the sRGB curve has a linear part near black). ``BlackPoint`` is not used.

**CalRGB.** The components ``A``, ``B``, ``C`` (limited to 0-1) become
``A' = A ** GammaR``, ``B' = B ** GammaG``, ``C' = C ** GammaB``
(``Gamma`` 1 when missing). Then, with ``Matrix = [XA YA ZA XB YB ZB XC YC ZC]``
(identity when missing)::

    X = XA * A' + XB * B' + XC * C'     (and Y, Z the same way)

The XYZ colour is relative to the ``WhitePoint``; it is scaled to the D50 white
point (``X * 0.96422 / Xw``, ``Y / Yw``, ``Z * 0.82521 / Zw``, the scaling Lab
colours use), converted to linear sRGB with the Bradford-adapted matrix for D50
(``3.1338561 -1.6168667 -0.4906146 / -0.9787684 1.9161415 0.0334540 /
0.0719453 -0.2289914 1.4052427``), limited to 0-1 and encoded with the sRGB
curve above. A colour of the ``WhitePoint`` therefore comes out white. This is
an approximation: the adaptation is a simple scaling in XYZ and ``BlackPoint`` is
not used. A parameter dictionary without a valid ``WhitePoint`` (three positive
numbers with ``Yw`` 1), or a ``Gamma`` or ``Matrix`` that is not positive
numbers or nine numbers, makes the image be read as ``DeviceGray`` or
``DeviceRGB``, as before. A calibrated space that is used as the ``Alternate`` of an
``ICCBased`` space is not used, the component count decides.

Every colour is converted once while it stays in a bounded cache (see below),
so a ``CalRGB`` photograph with very many distinct colours takes noticeably
longer than a ``DeviceRGB`` one, which is not converted at all.

**ICCBased Range.** The profile ``Range`` (default 0-1 for each component) is
also the default ``Decode`` of the space (ISO 32000-1, 8.9.5.2). Components
are limited to it, and the limited values are used unchanged as the
components of the gray, RGB or CMYK device space of ``N`` (which limits them
to 0-1), as an ``Alternate`` does for a profile that is not used (8.6.5.5). A
``Range`` that is missing, not 2 * ``N`` numbers in ascending pairs, or 0-1
changes nothing. It is not applied to a ``Lab`` alternate, which has its own
range.

.. _image-masks:

Soft masks and colour-key masks
-------------------------------

By default ``to_Pillow()`` returns the colour data of the image and ignores any
transparency, so its result keeps the same mode as in earlier releases. Pass
``apply_mask=True`` to get the transparency in an alpha channel:

.. code-block:: python

  rgba = image.to_Pillow(apply_mask=True)   # mode "RGBA" when a mask applies

When the image has no mask that can be used, the result is exactly what
``to_Pillow()`` returns, so the parameter is safe to pass for every image;
check ``rgba.mode`` (or ``"A" in rgba.getbands()``) to see whether a mask was
applied. The mode depends on the data, which is why it is a parameter you ask
for and not the default. The masks are read in this order, the first one found
wins (ISO 32000-1, 11.6.5.3):

* ``SMask``, a soft mask: a gray image whose samples (after its own ``Decode``)
  are the alpha, 0 transparent and 255 opaque. A mask of another size than the
  image is resampled to the size of the image (bilinear); a larger mask is
  reduced, the image is never enlarged. A mask of another bit depth is read like
  any gray image. If the mask has a ``Matte`` entry of the right size, the
  pre-blended colour of the image is undone,
  ``c = m + (c' - m) / alpha``, and the image is converted to RGB for that. The
  entry is ignored when the mask is not the size of the image, when the image is
  so large that the work (pixels times distinct alpha values) exceeds 2**30, or
  when the entry has the wrong length or non-numbers.
* ``Mask`` that is an image stream (an explicit stencil mask, ``ImageMask`` true):
  a sample of 1 (after ``Decode``) is transparent, 0 is opaque. It is resampled
  to the size of the image with the nearest neighbour.
* ``Mask`` that is an array, the colour-key mask: ``[min1 max1 ... minN maxN]``.
  A pixel is transparent when every stored sample lies within its range. The
  ranges apply to the samples before ``Decode`` (to the indexes of an
  ``Indexed`` image). For 16-bit samples the whole sample (0 to 65535) is compared
  with the range, not only its high byte; the colours of the result are still the
  high bytes, as without a mask. The ranges are ignored (the image is returned
  without alpha) for JPEG, JPEG 2000, CCITT and JBIG2 data, and arrays with a wrong
  length or with something other than integers.

An ``SMask`` or ``Mask`` entry that is missing, not an image, or an image
mask on an image that is itself a stencil, is ignored. A mask that cannot be
converted (a missing size, a size above the limits, an unknown colour space)
raises :class:`~pdfreader.exceptions.ImageConversionError`; call
``to_Pillow()`` without ``apply_mask`` to still get the image.

Inline images have no masks. Masks are not composited: the output is the image
and its alpha, as stored.

JPEG 2000 images
~~~~~~~~~~~~~~~~

The ``JPXDecode`` filter has two entries of its own (ISO 32000-1, table 89 and 7.4.9):

* ``SMaskInData`` says whether the JPEG 2000 data carries an opacity channel
  that is the soft mask of the image. With ``to_Pillow(apply_mask=True)``,
  ``0`` or absent (the default) drops that channel, as the specification asks
  a reader to ignore it, and gives an ``RGB`` or ``L`` image. ``1`` (the channel is a soft
  mask) and ``2`` (the colours are pre-blended with a background that the file
  does not name, so they cannot be restored) keep it as the alpha channel of an
  ``RGBA`` or ``LA`` image. The default ``to_Pillow()`` is not affected and
  returns whatever mode Pillow reads from the file. The specification forbids an
  ``SMask`` next to a non-zero ``SMaskInData``; if both are present the alpha
  channel and the ``SMask`` are multiplied.
* ``Decode`` is ignored for a ``JPXDecode`` image that is not an image mask
  (the specification says a reader shall ignore it), and so is
  ``BitsPerComponent``; the colour space comes from the JPEG 2000 file. ``to_Pillow()`` does the same, so there is nothing to
  apply per band.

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
