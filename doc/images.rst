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
Last filter ``DCTDecode`` or              Pillow opens the raw stream bytes
``JPXDecode``                             (``image.stream``) as a JPEG or
                                          JPEG 2000 file. Only the **last**
                                          filter is checked; any earlier
                                          filter, such as ``FlateDecode``, is
                                          not applied first.
Filter ``CCITTFaxDecode``, or             Mode ``1`` (1 bit per pixel) built
``ImageMask`` true                        from the decoded data.
``DeviceRGB``, ``RGB``, ``CalRGB``        Mode ``RGB``.
``DeviceCMYK``, ``CMYK``, ``CalCMYK``     Mode ``CMYK``.
``DeviceGrey``, ``G``, ``CalGrey``        Mode ``L``.
``DeviceGray`` (the spelling used by      Mode ``P``, not ``L``. The converter
the PDF specification)                    matches ``DeviceGrey`` only.
``ICCBased``                              Chosen by component count ``N``: 1,
                                          3 or 4 map to grey, RGB or CMYK. The
                                          ICC profile itself is ignored.
``Indexed``                               Mode ``P`` with the palette from the
                                          lookup table.
Any other name (``CalGray``,              Mode ``P``. Colours are probably
``Separation``, ``DeviceN``, ``Lab``)     wrong; inspect the PDF attributes.
========================================  =====================================

Other limits to know about:

* A colour space given as an array is read as ``[name, base, hival, lookup]``
  (the ``Indexed`` layout). An array colour space with fewer elements has no
  conversion path and is not supported.
* If the decoded data is shorter or longer than the size implied by the
  width, height and mode, the converter pads with zeros or truncates instead
  of raising. A damaged image can therefore convert to a visibly broken
  picture without an error.
* ``Decode`` arrays on non-mask images, ``SMask`` soft masks and ``Mask``
  colour-key masks are not applied. A base image and its mask are separate
  objects.
* The output is the image as stored. It is not composited with the page and
  is not clipped, rotated or scaled as drawn.

You can check the colour-space mapping yourself:

.. doctest::

  >>> from pdfreader.types.objects import Image
  >>> [Image.get_pil_colorspace(cs) for cs in ("DeviceRGB", "DeviceGrey", "DeviceGray")]
  ['RGB', 'L', 'P']

For the last rows of the table, read the raw attributes (``image.ColorSpace``,
``image.BitsPerComponent``, ``image.filtered``) and decode them with a library
that implements the colour space.

Handle JPEG images that have an earlier filter
----------------------------------------------

A PDF may chain filters, for example ``[/FlateDecode /DCTDecode]``. Because
``to_Pillow()`` skips the earlier filters, apply them yourself and open the
JPEG data with Pillow. The helper below does that and falls back to
``to_Pillow()`` for everything else.

.. doctest::

  >>> from io import BytesIO
  >>> from PIL import Image as PillowImage
  >>> from pdfreader.filters import apply_filter
  >>> def to_pillow(image):
  ...     filters = image.Filter
  ...     if not isinstance(filters, (list, tuple)):
  ...         filters = [filters] if filters else []
  ...     jpeg_index = next(
  ...         (i for i, name in enumerate(filters) if name in ("DCTDecode", "JPXDecode")),
  ...         None,
  ...     )
  ...     if jpeg_index is None:
  ...         return image.to_Pillow()
  ...     if jpeg_index != len(filters) - 1:
  ...         raise ValueError("JPEG filter must be last")
  ...     data = image.stream if hasattr(image, "stream") else image.data
  ...     params = image.DecodeParms
  ...     for i, filter_name in enumerate(filters[:jpeg_index]):
  ...         if isinstance(params, (list, tuple)):
  ...             filter_params = params[i] if i < len(params) else None
  ...         else:
  ...             filter_params = params
  ...         data = apply_filter(filter_name, data, filter_params)
  ...     pil_image = PillowImage.open(BytesIO(data))
  ...     pil_image.load()
  ...     return pil_image
  >>> with open(service_desk, "rb") as fd:
  ...     viewer = SimplePDFViewer(fd)
  ...     viewer.render()
  ...     photo = to_pillow(viewer.canvas.images["Im2"])
  >>> photo.format, photo.mode, photo.size
  ('JPEG', 'RGB', (320, 180))

The sample file has a plain single-filter JPEG, so this run does not exercise
the filter-chain branch. No repository sample covers that branch.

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
  because an earlier filter was not applied. Use the helper above.

Wrong colours but no error
  Compare ``image.ColorSpace`` with the table above. ``DeviceGray`` and other
  unlisted spaces fall into mode ``P``.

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
