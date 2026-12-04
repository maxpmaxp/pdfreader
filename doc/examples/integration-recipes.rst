.. meta::
   :description: Integration recipes for using pdfreader with FastAPI uploads, batch jobs, search indexing, streaming pipelines, file-like streams, and optional OCR.
   :og:title: pdfreader integration recipes
   :og:description: Copy-paste integration examples for FastAPI, batch processing, search indexing, streaming output, seekable streams, and OCR fallback.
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
   from pdfreader.exceptions import PDFException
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
       except (PDFException, AttributeError, IndexError, TypeError, ValueError) as exc:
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
   from pdfreader.exceptions import PDFException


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
       except (PDFException, AttributeError, IndexError, TypeError, ValueError) as exc:
           # Keep the batch moving, but make the failed input visible.
           print("Skipping {}: {}".format(pdf_path, exc))
           continue
       output_path = output_dir / (pdf_path.stem + ".txt")
       output_path.write_text(text, encoding="utf-8")

The viewer iterator returns a copied canvas for each page. If a job needs raw
document structure or metadata instead of interpreted page content, use
:class:`~pdfreader.document.PDFDocument` with the same file-lifetime pattern.

Keep directory discovery deterministic by sorting paths, and make the output
contract explicit. The loop above produces one text file per input and keeps
only one document's text in memory; it does not make the complete batch
available as a Python list. The JSON Lines recipes below emit one page at a
time when the output itself must also stay bounded.


Manifest-driven extraction with retries and checkpoints
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

A manifest gives each input a stable, unique identifier and makes the set of
files independent of directory enumeration. JSON Lines is convenient for
manifests; blank lines are ignored and paths are resolved relative to the
manifest file. The ``id`` values must be unique across the manifest because
they are also the downstream idempotency keys.

.. code-block:: json

   {"id": "invoice-001", "path": "incoming/2024-01/invoice-001.pdf"}
   {"id": "invoice-002", "path": "incoming/2024-01/invoice-002.pdf"}

The following runner writes one result per manifest entry, records optional
glyph diagnostics, retries only I/O errors, and stops at the first permanent
failure. Duplicate ids are rejected while the manifest is read. A later run
retries that entry and continues in manifest order. Keep
the manifest stable while a run is in progress and let one process own the
output and checkpoint files.

.. code-block:: python

   import json
   import os
   import time
   import traceback
   from pathlib import Path

   from pdfreader import CacheLimits, SimplePDFViewer
   from pdfreader.exceptions import PDFException


   # Malformed files can still surface built-in errors, so keep these catches
   # next to PDFException.
   PDF_ERRORS = (
       AttributeError,
       KeyError,
       PDFException,
       IndexError,
       TypeError,
       ValueError,
   )
   RETRYABLE_ERRORS = (OSError,)
   COLLECT_GLYPH_DIAGNOSTICS = True
   CACHE_LIMITS = CacheLimits(
       resolved_objects=512,
       registry_objects=1024,
       decoders=128,
       cmaps=128,
       pages=1,
       canvases=1,
   )


   def text_from_canvas(canvas):
       fragments = list(canvas.strings)
       for form_canvas in canvas.forms.values():
           fragments.extend(text_from_canvas(form_canvas))
       return "".join(fragments)


   def read_manifest(manifest_path):
       manifest_path = Path(manifest_path)
       seen_ids = set()
       with manifest_path.open("r", encoding="utf-8") as manifest:
           for line_number, line in enumerate(manifest, 1):
               if not line.strip():
                   continue
               try:
                   entry = json.loads(line)
                   document_id = entry["id"]
                   document_path = Path(entry["path"])
               except (ValueError, KeyError, TypeError) as error:
                   raise ValueError(
                       "Invalid manifest line {}: {}".format(
                           line_number, error
                       )
                   ) from error
               if not isinstance(document_id, str) or not document_id:
                   raise ValueError(
                       "Manifest line {} has an empty id".format(line_number)
                   )
               if document_id in seen_ids:
                   raise ValueError(
                       "Manifest line {} repeats id {!r}".format(
                           line_number, document_id
                       )
                   )
               seen_ids.add(document_id)
               if not document_path.is_absolute():
                   document_path = manifest_path.parent / document_path
               yield line_number, document_id, document_path


   def diagnostic_record(diagnostic):
       return {
           "font_key": str(diagnostic.font_key),
           "code_hex": diagnostic.code_hex,
           "count": diagnostic.count,
           "resource_names": list(diagnostic.resource_names),
           "page_numbers": list(diagnostic.page_numbers),
           "contexts_truncated": diagnostic.contexts_truncated,
       }


   def failure_record(document_id, path, attempt, error):
       return {
           "id": document_id,
           "path": str(path),
           "status": "error",
           "attempt": attempt,
           "error_type": type(error).__name__,
           "error": str(error),
           "traceback": traceback.format_exc(limit=3),
       }


   def extract_entry(document_id, path, max_attempts=3):
       for attempt in range(1, max_attempts + 1):
           try:
               with path.open("rb") as stream:
                   viewer = SimplePDFViewer(
                       stream,
                       cache_limits=CACHE_LIMITS,
                       collect_glyph_diagnostics=COLLECT_GLYPH_DIAGNOSTICS,
                   )
                   pages = []
                   for canvas in viewer:
                       pages.append(text_from_canvas(canvas).strip())
                   diagnostics = [
                       diagnostic_record(item)
                       for item in viewer.glyph_diagnostics
                   ]
               return {
                   "id": document_id,
                   "path": str(path),
                   "status": "ok",
                   "attempt": attempt,
                   "text": "\n".join(pages),
                   "diagnostics": diagnostics,
               }
           except RETRYABLE_ERRORS as error:
               if attempt < max_attempts:
                   time.sleep(2 ** (attempt - 1))
                   continue
               return failure_record(document_id, path, attempt, error)
           except PDF_ERRORS as error:
               return failure_record(document_id, path, attempt, error)


   def read_checkpoint(checkpoint_path, output_path):
       if not checkpoint_path.exists():
           if output_path.exists() and output_path.stat().st_size:
               raise ValueError(
                   "Output exists without a checkpoint; choose a new output"
               )
           return 1, 0
       with checkpoint_path.open("r", encoding="utf-8") as checkpoint:
           state = json.load(checkpoint)
       next_line = state.get("next_line")
       if "output_offset" not in state:
           raise ValueError("Checkpoint is missing output_offset")
       output_offset = state["output_offset"]
       if isinstance(next_line, bool) or not isinstance(next_line, int):
           raise ValueError("Checkpoint next_line must be an integer")
       if next_line < 1:
           raise ValueError("Checkpoint next_line must be positive")
       if isinstance(output_offset, bool) or not isinstance(output_offset, int):
           raise ValueError("Checkpoint output_offset must be an integer")
       if output_offset < 0:
           raise ValueError("Checkpoint output_offset must not be negative")
       return next_line, output_offset


   def write_checkpoint(checkpoint_path, next_line, output_offset):
       temporary_path = checkpoint_path.with_name(
           checkpoint_path.name + ".tmp"
       )
       with temporary_path.open("w", encoding="utf-8") as checkpoint:
           json.dump(
               {"next_line": next_line, "output_offset": output_offset},
               checkpoint,
           )
           checkpoint.write("\n")
           checkpoint.flush()
           os.fsync(checkpoint.fileno())
       os.replace(str(temporary_path), str(checkpoint_path))


   def run_manifest(manifest_path, output_path, checkpoint_path):
       manifest_path = Path(manifest_path)
       output_path = Path(output_path)
       checkpoint_path = Path(checkpoint_path)
       next_line, output_offset = read_checkpoint(
           checkpoint_path, output_path
       )
       mode = "r+b" if output_path.exists() else "w+b"
       with output_path.open(mode) as output:
           if output_offset > output_path.stat().st_size:
               raise ValueError(
                   "Checkpoint points past the end of the output"
               )
           output.seek(output_offset)
           output.truncate()
           for line_number, document_id, path in read_manifest(manifest_path):
               if line_number < next_line:
                   continue
               result = extract_entry(document_id, path)
               entry_offset = output_offset
               output.write(
                   (json.dumps(result, ensure_ascii=False) + "\n").encode(
                       "utf-8"
                   )
               )
               output.flush()
               os.fsync(output.fileno())
               output_offset = output.tell()
               if result["status"] != "ok":
                   # Keep the error record for inspection, but checkpoint
                   # before it so the next run replaces it with the retry.
                   write_checkpoint(
                       checkpoint_path, line_number, entry_offset
                   )
                   break
               write_checkpoint(
                   checkpoint_path, line_number + 1, output_offset
               )


   run_manifest(
       "manifest.jsonl",
       "extraction-results.jsonl",
       "extraction.checkpoint.json",
   )

Glyph diagnostics bound the number of remembered page and resource contexts
per distinct unresolved code, but they do not cap the number of distinct codes.
For untrusted or high-cardinality inputs, set
``COLLECT_GLYPH_DIAGNOSTICS = False`` for the bounded-memory batch lane, or
clear ``viewer.glyph_diagnostics`` after each page while emitting a capped
summary. :class:`~pdfreader.CacheLimits` does not limit diagnostic entries.

The checkpoint stores the next manifest line and the durable output byte
offset, not a complete set of completed identifiers, so its memory cost is
constant. On startup, the runner truncates uncheckpointed bytes before retrying;
this keeps a crash during a JSON Lines write from creating an incomplete line.
The output and checkpoint replacements are still separate operations, so
consumers should deduplicate or upsert by the unique stable ``id`` and treat
``status: "error"`` as a diagnostic record rather than extracted content. A
permanent failure leaves its error record at the end of the output and its
manifest line remains the next line to retry; the next run truncates that
record and writes the retry result in its place, so a finished output holds
exactly one record per ``id``. If the application must continue past permanent failures, add a
separate policy for acknowledging those identifiers; do not silently mark them
complete.


Search-index documents
~~~~~~~~~~~~~~~~~~~~~~

Search systems commonly index one page or chunk per document. Generating a
plain dictionary keeps the integration dependency-free: pass each yielded
record to the application's index adapter, or serialize it as JSON Lines. The
stable identifier comes from the caller rather than from a path stem, so two
files with the same name can coexist.

.. code-block:: python

   import json
   import sys
   from pathlib import Path

   from pdfreader import CacheLimits, SimplePDFViewer
   from pdfreader.exceptions import PDFException


   def text_from_canvas(canvas):
       fragments = list(canvas.strings)
       for form_canvas in canvas.forms.values():
           fragments.extend(text_from_canvas(form_canvas))
       return "".join(fragments)


   def decode_pdf_text(value):
       if not isinstance(value, bytes):
           return value
       if value.startswith(b"\xfe\xff"):
           return value[2:].decode("utf-16-be", "replace")
       if value.startswith(b"\xff\xfe"):
           return value[2:].decode("utf-16-le", "replace")
       return value.decode("utf-8", "replace")


   def serializable_metadata(viewer):
       metadata = viewer.metadata or {}
       result = {}
       for key in ("Title", "Author", "Subject", "Keywords"):
           value = metadata.get(key)
           if isinstance(value, bytes):
               value = decode_pdf_text(value)
           elif value is not None and not isinstance(
               value, (bool, int, float, str)
           ):
               value = str(value)
           if value is not None:
               result[key.lower()] = value
       return result


   def iter_search_documents(document_id, path):
       limits = CacheLimits(pages=1, canvases=1)
       with Path(path).open("rb") as stream:
           viewer = SimplePDFViewer(stream, cache_limits=limits)
           pdf_metadata = serializable_metadata(viewer)
           for page_number, canvas in enumerate(viewer, 1):
               yield {
                   "id": "{}#page-{}".format(document_id, page_number),
                   "text": text_from_canvas(canvas).strip(),
                   "metadata": {
                       "document_id": document_id,
                       "page": page_number,
                       "source": str(path),
                       "pdf": pdf_metadata,
                   },
               }


   input_dir = Path("incoming")
   for pdf_path in sorted(input_dir.glob("*.pdf")):
       document_id = pdf_path.relative_to(input_dir).as_posix()
       try:
           # Buffer one document so a failing file indexes nothing.
           index_documents = list(iter_search_documents(document_id, pdf_path))
       except (PDFException, AttributeError, IndexError, TypeError,
               ValueError) as exc:
           sys.stderr.write("Skipping {}: {}\n".format(document_id, exc))
           continue
       for index_document in index_documents:
           print(json.dumps(index_document, ensure_ascii=False))

The JSON output is an application boundary, not a ``pdfreader`` API: replace
the ``print`` call with the vendor SDK or HTTP client already used by the
service. Do not pass
arbitrary PDF metadata objects directly to a JSON encoder; the example selects
common scalar fields and converts other selected values to text. Empty pages
are emitted with stable page identifiers so the caller can choose whether to
index or filter them. A document that fails to parse is reported on standard
error and skipped as a whole.


JSON Lines and streaming pipeline output
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

For a Unix pipe, queue, object-store writer, or other incremental sink, yield
one page record while the file remains open and write it immediately. The
generator owns the stream for the duration of iteration; fully consume it or
close it if a consumer stops early. The cache limits bound retained parser and
viewer entries, while the output sink must avoid collecting all records.

.. code-block:: python

   import json
   import sys
   from pathlib import Path

   from pdfreader import CacheLimits, SimplePDFViewer
   from pdfreader.exceptions import PDFException


   def text_from_canvas(canvas):
       fragments = list(canvas.strings)
       for form_canvas in canvas.forms.values():
           fragments.extend(text_from_canvas(form_canvas))
       return "".join(fragments)


   def iter_page_records(path):
       limits = CacheLimits(
           resolved_objects=512,
           registry_objects=1024,
           decoders=128,
           cmaps=128,
           pages=1,
           canvases=1,
       )
       with Path(path).open("rb") as stream:
           viewer = SimplePDFViewer(stream, cache_limits=limits)
           for page_number, canvas in enumerate(viewer, 1):
               yield {
                   "source": str(path),
                   "page": page_number,
                   "text": text_from_canvas(canvas).strip(),
               }


   def write_json_lines(records, destination):
       for record in records:
           destination.write(json.dumps(record, ensure_ascii=False))
           destination.write("\n")
           destination.flush()


   def iter_all_records(paths):
       for path in paths:
           try:
               for record in iter_page_records(path):
                   yield record
           except (PDFException, AttributeError, IndexError, TypeError,
                   ValueError) as exc:
               # Pages already written stay written; move to the next file.
               sys.stderr.write("Skipping rest of {}: {}\n".format(path, exc))


   input_dir = Path("incoming")
   paths = sorted(input_dir.glob("*.pdf"))
   write_json_lines(iter_all_records(paths), sys.stdout)

The generators preserve directory order and page order. A file that fails
partway keeps the page records already written and the run continues with the
next file. Replace
``sys.stdout`` with a file or queue writer when appropriate, and define whether
the sink applies backpressure or retries a failed write. A page-sized record is
not a hard byte limit: unusually large text, images, or downstream buffers can
still raise peak memory, so enforce application-level size limits as well.


Multiprocessing and document-local isolation
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Parallelize at document boundaries, not inside a single viewer. Each worker
opens its own binary stream and constructs its own
:class:`~pdfreader.viewer.SimplePDFViewer`; never pass an open stream, viewer,
canvas, or parser to a worker. The bounded queue below preserves input order.
An unordered pool can improve throughput when ordering is not part of the
output contract, but callers must then record an explicit sequence or stable
document identifier.

.. code-block:: python

   from collections import deque
   import json
   import multiprocessing
   import os
   import sys
   from pathlib import Path

   from pdfreader import CacheLimits, SimplePDFViewer
   from pdfreader.exceptions import PDFException


   # Malformed files can still surface built-in errors, so keep these catches
   # next to PDFException.
   PDF_ERRORS = (
       AttributeError,
       KeyError,
       PDFException,
       IndexError,
       TypeError,
       ValueError,
   )


   def text_from_canvas(canvas):
       fragments = list(canvas.strings)
       for form_canvas in canvas.forms.values():
           fragments.extend(text_from_canvas(form_canvas))
       return "".join(fragments)


   def extract_text(path):
       limits = CacheLimits(pages=1, canvases=1)
       with Path(path).open("rb") as stream:
           viewer = SimplePDFViewer(stream, cache_limits=limits)
           pages = []
           for canvas in viewer:
               pages.append(text_from_canvas(canvas).strip())
           return "\n".join(pages)


   def extract_one(path_name):
       try:
           return {
               "path": path_name,
               "status": "ok",
               "text": extract_text(path_name),
           }
       except (OSError,) + PDF_ERRORS as error:
           return {
               "path": path_name,
               "status": "error",
               "error_type": type(error).__name__,
               "error": str(error),
           }


   def iter_ordered_results(pool, path_names, max_in_flight):
       pending = deque()
       for path_name in path_names:
           pending.append(pool.apply_async(extract_one, (path_name,)))
           if len(pending) >= max_in_flight:
               yield pending.popleft().get()
       while pending:
           yield pending.popleft().get()


   if __name__ == "__main__":
       input_dir = Path("incoming")
       path_names = (
           str(path) for path in sorted(input_dir.glob("*.pdf"))
       )
       processes = max(1, min(4, os.cpu_count() or 1))
       context = multiprocessing.get_context("spawn")
       with context.Pool(processes=processes) as pool:
           for result in iter_ordered_results(
               pool, path_names, max_in_flight=processes * 2
           ):
               sys.stdout.write(json.dumps(result, ensure_ascii=False))
               sys.stdout.write("\n")
               sys.stdout.flush()

The bounded pending queue keeps at most ``max_in_flight`` document-sized
results submitted but not yet emitted, while each worker can still hold one
current page and one document-sized result. Use the page-wise JSON Lines
generator when a document-sized result is too large, and choose process counts
from measured CPU and memory limits. Parser caches and glyph diagnostics are
document-local; process isolation also prevents one input's viewer state from
being reused for another input.


Integration contracts and current API boundary
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

``pdfreader`` requires a seekable binary stream and keeps the document or
viewer usable only while that stream remains open. Close streams created by the
application, and do not close framework-owned streams such as FastAPI's
``UploadFile.file``. Failures caused by PDF input commonly surface as
:class:`~pdfreader.exceptions.PDFException`; its focused parser subclasses
include :class:`~pdfreader.exceptions.ParserException` and
:class:`~pdfreader.exceptions.EOFException`. Page lookup and unsupported input
can also surface as ``IndexError``, ``TypeError``, or ``ValueError``. Preserve
the exception type and input identifier in diagnostics instead of treating a
successful object lookup as proof that every page is valid.

The package also provides a documented ``pdfreader`` command and equivalent
``python -m pdfreader`` entry point for file and standard-input reports. These
recipes keep using the Python APIs because they need application-owned streams,
structured error handling, and custom response shapes; use :doc:`../cli` when
the versioned command-line JSON contract is sufficient.


Streaming and file-like inputs
------------------------------

``PDFDocument`` and ``SimplePDFViewer`` accept binary file-like objects, but
the parser needs random access while it scans cross-reference data and page
content. A one-pass, non-seekable pipe is therefore not a suitable input on
its own. The command-line interface buffers ``-`` (standard input) into a
seekable in-memory stream; application code should use ``BytesIO`` for an
already-buffered payload, or spool incoming chunks to a seekable temporary
file when the payload may be large:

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
