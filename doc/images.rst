.. meta::
   :description: Extract PDF image XObjects, inline images, and image masks with pdfreader and convert supported image data to Pillow images.
   :og:title: Extract images from PDF pages with pdfreader
   :og:description: Choose between PDFDocument resources and SimplePDFViewer canvases for PDF image extraction, including inline images and masks.
   :og:site_name: pdfreader documentation
   :og:type: article

Extract images from PDF pages with pdfreader
============================================

pdfreader exposes the image objects stored in a PDF. It does not rasterize a
complete page. There are two image forms to account for:

* image XObjects referenced from a page resource dictionary; and
* inline images embedded in a page content stream between ``BI``, ``ID``, and
  ``EI`` operators.

Use :class:`~pdfreader.viewer.SimplePDFViewer` when the application already
works page by page. Use :class:`~pdfreader.document.PDFDocument` when it needs
to inspect resource dictionaries or other PDF objects directly. The existing
:doc:`examples/extract_image` page shows both approaches with repository
fixtures.

Extract images from a rendered page
-----------------------------------

After :meth:`~pdfreader.viewer.SimplePDFViewer.render`, top-level image
XObjects are in the canvas ``images`` dictionary and inline images are in the
``inline_images`` list:

.. code-block:: python

  from io import BytesIO

  from PIL import Image as PillowImage
  from pdfreader import SimplePDFViewer
  from pdfreader.filters import apply_filter


  def to_pillow(image):
      filters = image.Filter
      if not isinstance(filters, (list, tuple)):
          filters = [filters] if filters else []
      jpeg_index = next(
          (index for index, name in enumerate(filters)
           if name in ("DCTDecode", "JPXDecode")),
          None,
      )
      if jpeg_index is None:
          return image.to_Pillow()
      if jpeg_index != len(filters) - 1:
          raise ValueError("JPEG filter must be last")
      has_stream = hasattr(image, "stream")
      data = image.stream if has_stream else image.data
      params = image.DecodeParms
      for index, filter_name in enumerate(filters[:jpeg_index]):
          if isinstance(params, (list, tuple)):
              filter_params = params[index] if index < len(params) else None
          else:
              filter_params = params
          data = apply_filter(filter_name, data, filter_params)
      pil_image = PillowImage.open(BytesIO(data))
      pil_image.load()
      return pil_image

  with open("document.pdf", "rb") as stream:
      viewer = SimplePDFViewer(stream)
      viewer.navigate(1)
      viewer.render()

      for name, image in viewer.canvas.images.items():
          to_pillow(image).save("xobject-{}.png".format(name))

      for number, image in enumerate(viewer.canvas.inline_images):
          to_pillow(image).save("inline-{}.png".format(number))

``images`` is keyed by the resource name used by the page. Form XObjects are
rendered into nested canvases for text, but the current ``FormViewer`` does not
populate nested image collections for image ``Do`` operations. Use
``Resources.from_page(page).XObject`` to inspect page-level PDF-native image
resources. When an image is referenced only from a form, inspect that form's
own resource dictionary too; nested forms can have another ``Resources.XObject``
dictionary of their own. For example:

.. code-block:: python

  from pdfreader import PDFDocument
  from pdfreader.viewer.resources import Resources


  def image_xobjects(resources):
      for name, xobject in resources.XObject.items():
          if getattr(xobject, "Subtype", None) == "Image":
              yield name, xobject
          elif getattr(xobject, "Subtype", None) == "Form" and xobject.Resources:
              yield from image_xobjects(Resources(**xobject.Resources))

  with open("document.pdf", "rb") as stream:
      document = PDFDocument(stream)
      page = document.page(1)
      for name, image in image_xobjects(Resources.from_page(page)):
          print(name, image.Width, image.Height)

Use a renderer when the application needs images after complete form
composition.

Inspect image resources directly
---------------------------------

For low-level access, resolve the page's resource entry with
:class:`~pdfreader.document.PDFDocument`:

.. code-block:: python

  from pdfreader import PDFDocument
  from pdfreader.viewer.resources import Resources

  with open("document.pdf", "rb") as stream:
      document = PDFDocument(stream)
      page = document.page(1)
      xobjects = Resources.from_page(page).XObject

      for name in xobjects:
          image = xobjects[name]
          if getattr(image, "Subtype", None) == "Image":
              print(name, image.Width, image.Height, image.Filter)

``Resources.from_page`` applies inherited page-tree resource dictionaries. The
image object exposes its PDF dictionary attributes, encoded ``stream``, and
decoded :attr:`~pdfreader.types.objects.Image.filtered` stream. Use
:meth:`~pdfreader.types.objects.Image.to_Pillow` when the application needs a
Pillow object rather than PDF-native bytes.

Masks and conversion limits
----------------------------

An image with ``ImageMask`` set is a stencil mask, not necessarily a complete
standalone picture. It is available through the same image collections; see
the mask example in :doc:`examples/extract_image`.

``to_Pillow()`` converts image data using the image filters and color spaces
supported by the current parser and Pillow. It can fail for a malformed image
or a PDF feature that this release does not decode. Inspect the PDF attributes
and ``filtered`` data when the application needs to diagnose that boundary.

Pillow is a normal runtime dependency of the current pdfreader package, so no
separate image extra or external PDF engine is required for this API. This
workflow does not provide OCR, page rendering, or image editing. For scanned
pages, extract the image and pass it to a separate OCR or image-processing
workflow.
