.. meta::
   :description: Integration recipes for using pdfreader with FastAPI uploads, batch jobs, file-like streams, and optional OCR.
   :og:title: pdfreader integration recipes
   :og:description: Copy-paste integration examples for FastAPI, batch processing, seekable streams, and OCR fallback.
   :og:site_name: pdfreader documentation
   :og:type: article


Integration recipes
===================

These recipes show where ``pdfreader`` fits in a larger application. It parses
PDF structure and, through :class:`~pdfreader.viewer.SimplePDFViewer`,
interprets page content into a :class:`~pdfreader.viewer.SimpleCanvas`. It does
not provide a web framework, run OCR, or reconstruct a rasterized page layout.

The examples use regular Python code blocks rather than doctests so that they
can be copied into an application and adapted to its error handling, limits,
and observability. ``pdfreader`` supports Python 3.6 through 3.14; the syntax
below stays within that range.


FastAPI uploads
---------------

FastAPI's ``UploadFile`` exposes the uploaded content through
``UploadFile.file``. That object is normally seekable, so it can be passed to
``SimplePDFViewer`` without copying the upload into another ``bytes`` object.
FastAPI's multipart support is optional application setup:

.. code-block:: console

   python -m pip install fastapi python-multipart

These packages are not ``pdfreader`` dependencies. The endpoint below extracts
the first page to keep request work and response size predictable. For larger
uploads, enforce request-size and timeout limits at the application or proxy
boundary as well.

.. code-block:: python

   from fastapi import FastAPI, File, HTTPException, UploadFile
   from pdfreader import SimplePDFViewer
   from pdfreader.exceptions import EOFException, ParserException
   from starlette.concurrency import run_in_threadpool

   app = FastAPI()


   def _text_from_canvas(canvas):
       """Join page text and each stored form canvas once."""
       fragments = list(canvas.strings)
       for form_canvas in canvas.forms.values():
           fragments.extend(_text_from_canvas(form_canvas))
       return "".join(fragments)


   def _extract_first_page(stream):
       viewer = SimplePDFViewer(stream)
       viewer.render()
       return _text_from_canvas(viewer.canvas).strip()


   @app.post("/extract-first-page")
   async def extract_first_page(file: UploadFile = File(...)):
       # content_type is client-provided metadata, not PDF validation. The
       # parser remains the authority on whether the bytes are a PDF.
       allowed_types = (None, "application/pdf", "application/octet-stream")
       if file.content_type not in allowed_types:
           raise HTTPException(status_code=415, detail="Expected a PDF upload")

       try:
           await file.seek(0)
           text = await run_in_threadpool(_extract_first_page, file.file)
       except (EOFException, ParserException, IndexError, TypeError, ValueError) as exc:
           raise HTTPException(
               status_code=422, detail="Invalid or unsupported PDF"
           ) from exc

       # FastAPI owns file.file and closes it after the request. Do not close
       # it here unless the application created the stream itself.
       return {"filename": file.filename, "text": text}

The text helper is intentionally simple. ``SimpleCanvas`` stores form canvases
by resource name rather than by every ``Do`` invocation, so form text is
appended after page text and a form invoked more than once is included once.
Use this recipe when that ordering and deduplication are acceptable. A
position-sensitive or invocation-complete extractor needs a custom viewer or a
lower-level content-stream pass.

``SimplePDFViewer`` starts at page one, and ``render()`` populates the current
page's canvas. If the endpoint needs all pages, iterate over ``viewer`` and
join each canvas's ``strings``; use an output or streaming response so the
entire extracted document does not have to remain in memory.


Batch processing
----------------

For a directory job, open each path in binary mode and close it as soon as that
document has been processed. The optional :class:`~pdfreader.CacheLimits`
settings keep only one page and one rendered canvas in the viewer cache while
the job walks a document. Cache limits count cached entries, not bytes, so
application-level input and output limits are still useful.

.. code-block:: python

   from pathlib import Path

   from pdfreader import CacheLimits, SimplePDFViewer
   from pdfreader.exceptions import EOFException, ParserException


   def text_from_canvas(canvas):
       """Join page text and each stored form canvas once."""
       fragments = list(canvas.strings)
       for form_canvas in canvas.forms.values():
           fragments.extend(text_from_canvas(form_canvas))
       return "".join(fragments)


   def extract_text(path):
       limits = CacheLimits(pages=1, canvases=1)
       with path.open("rb") as stream:
           viewer = SimplePDFViewer(stream, cache_limits=limits)
           page_text = []
           for canvas in viewer:
               text = text_from_canvas(canvas).strip()
               if text:
                   page_text.append(text)
           return "\n".join(page_text)


   input_dir = Path("incoming")
   output_dir = Path("extracted")
   output_dir.mkdir(exist_ok=True)

   for pdf_path in sorted(input_dir.glob("*.pdf")):
       try:
           text = extract_text(pdf_path)
       except (EOFException, ParserException, IndexError, TypeError, ValueError) as exc:
           # Keep the batch moving, but make the failed input visible.
           print("Skipping {}: {}".format(pdf_path, exc))
           continue
       output_path = output_dir / (pdf_path.stem + ".txt")
       output_path.write_text(text, encoding="utf-8")

The viewer iterator returns a copied canvas for each page. If a job needs raw
document structure or metadata instead of interpreted page content, use
:class:`~pdfreader.document.PDFDocument` with the same file-lifetime pattern.


Streaming and file-like inputs
------------------------------

``PDFDocument`` and ``SimplePDFViewer`` accept binary file-like objects, but
the parser needs random access while it scans cross-reference data and page
content. A one-pass, non-seekable pipe is therefore not a suitable input on
its own. Use ``BytesIO`` for an already-buffered payload, or spool incoming
chunks to a seekable temporary file when the payload may be large:

.. code-block:: python

   from io import BytesIO
   from tempfile import SpooledTemporaryFile

   from pdfreader import SimplePDFViewer


   def text_from_canvas(canvas):
       """Join page text and each stored form canvas once."""
       fragments = list(canvas.strings)
       for form_canvas in canvas.forms.values():
           fragments.extend(text_from_canvas(form_canvas))
       return "".join(fragments)


   def text_from_stream(stream):
       viewer = SimplePDFViewer(stream)
       page_text = []
       for canvas in viewer:
           text = text_from_canvas(canvas).strip()
           if text:
               page_text.append(text)
       return "\n".join(page_text)


   def text_from_bytes(payload):
       with BytesIO(payload) as stream:
           return text_from_stream(stream)


   def text_from_chunks(chunks):
       # Stays in memory up to the threshold, then rolls over to disk.
       with SpooledTemporaryFile(
           max_size=8 * 1024 * 1024, mode="w+b"
       ) as stream:
           for chunk in chunks:
               stream.write(chunk)
           stream.seek(0)
           return text_from_stream(stream)

``SpooledTemporaryFile`` and ``BytesIO`` are standard-library options; no
additional stream adapter is required. Close a stream that your code created,
as in the examples. For a framework-owned stream such as FastAPI's
``UploadFile.file``, reset its position and let the framework manage its
lifetime.


OCR fallback for image-only pages
---------------------------------

Install OCR tooling only for an application that needs it:

.. code-block:: console

   python -m pip install pytesseract

The Tesseract executable is a separate system installation and must be
available on ``PATH`` (or configured through ``pytesseract``). Neither
``pytesseract`` nor Tesseract is a ``pdfreader`` dependency.

The fallback below first uses decoded PDF text. Only when a page has no decoded
strings does it pass embedded image objects to OCR. ``SimplePDFViewer`` exposes
page-level XObject images through ``canvas.images`` and inline images through
``canvas.inline_images``. Form canvases contain decoded text and inline images,
but the current ``FormViewer`` does not populate image collections for image
``Do`` operations or recursively render nested form XObjects. This recipe
handles top-level page images and inline images in the page and directly
rendered form canvases; nested form canvases are not rendered by the current
viewer, and form-owned image XObjects are not extracted.
``to_Pillow()`` converts supported objects to Pillow images. This is the
boundary: ``pdfreader`` reads the PDF image objects, while Pillow and Tesseract
perform image conversion and OCR respectively.

.. code-block:: python

   from io import BytesIO
   from pathlib import Path

   import pytesseract
   from PIL import Image as PillowImage
   from pdfreader import SimplePDFViewer
   from pdfreader.filters import apply_filter


   def iter_inline_images(canvas):
       for image in canvas.inline_images:
           yield image
       for form_canvas in canvas.forms.values():
           for image in form_canvas.inline_images:
               yield image


   def iter_images(canvas):
       for image in canvas.images.values():
           yield image
       for image in iter_inline_images(canvas):
           yield image


   def text_from_canvas(canvas):
       """Join page text and each stored form canvas once."""
       fragments = list(canvas.strings)
       for form_canvas in canvas.forms.values():
           fragments.extend(text_from_canvas(form_canvas))
       return "".join(fragments)


   def to_pillow(image):
       # Inline JPEG/JPX images expose their encoded bytes as ``data`` rather
       # than the stream attribute used by PDF image XObjects.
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


   def ocr_canvas(canvas):
       recognized = []
       for image in iter_images(canvas):
           try:
               pil_image = to_pillow(image)
           except (AttributeError, KeyError, NotImplementedError, OSError, TypeError, ValueError):
               # An unsupported or malformed image should not discard the
               # other images on this page.
               continue
           try:
               text = pytesseract.image_to_string(pil_image).strip()
           finally:
               pil_image.close()
           if text:
               recognized.append(text)
       return "\n".join(recognized)


   def extract_with_ocr_fallback(path):
       with Path(path).open("rb") as stream:
           viewer = SimplePDFViewer(stream)
           for page_number, canvas in enumerate(viewer, 1):
               text = text_from_canvas(canvas).strip()
               if not text:
                   text = ocr_canvas(canvas)
               yield page_number, text


   for page_number, text in extract_with_ocr_fallback("scanned.pdf"):
       print("Page {}: {}".format(page_number, text))

This fallback is most useful when a scanned page is stored as one or more
embedded images. ``pdfreader`` does not rasterize the complete composed page,
infer reading order, or invoke an OCR engine. PDFs that need full-page
rasterization, layout-aware OCR, or deskewing require a separate renderer and
OCR pipeline, which should remain an explicit application choice.
