.. meta::
   :description: Diagnose malformed or partially damaged PDF files with pdfreader parser exceptions, page-tree inspection, and best-effort object lookup.
   :og:title: Diagnose malformed PDFs with pdfreader
   :og:description: Separate parser failures from page-content failures and understand pdfreader's limited best-effort recovery for damaged PDF structure.
   :og:site_name: pdfreader documentation
   :og:type: article

Diagnose malformed PDFs with pdfreader
======================================

pdfreader parses the PDF structure directly. A file that opens in a desktop
viewer may still contain missing headers, invalid cross-reference data,
truncated streams, or objects that are not reachable through its index. Treat
successful parsing as a result to verify, not as proof that every object is
valid.

Capture parser failures
-----------------------

The parser reports structural failures through the broad
:class:`~pdfreader.exceptions.PDFException` boundary. Structural failures
continue to use :class:`~pdfreader.exceptions.ParserException` or
:class:`~pdfreader.exceptions.EOFException` as focused compatibility types;
both are covered by :class:`~pdfreader.exceptions.ParseException`. Filter, encryption,
resource, navigation, and extraction failures have their own focused bases.
For an application-wide boundary, catch ``PDFException``:

.. code-block:: python

  from pdfreader import PDFDocument
  from pdfreader.exceptions import PDFException

  try:
      with open("suspect.pdf", "rb") as stream:
          document = PDFDocument(stream)
          print(document.header.version)
          print(document.page_tree_statistics)
  except PDFException as error:
      print("Could not read PDF: {}".format(error))

Inspect ``error.context`` for safe fields such as ``page``, ``object_ref``,
``operator``, ``filter``, ``resource``, and ``recovery_action``. The exception
message is useful evidence, but it is not a repair diagnosis. It does not
include file paths, passwords, process state, or raw stream bytes. Some
programming and configuration errors remain ordinary ``TypeError``,
``ValueError``, or ``KeyError`` exceptions.
Keep the input file and the operation that failed when reporting a
reproducible problem.

Separate structure from page content
-------------------------------------

If construction succeeds, inspect the document before rendering every page:

.. code-block:: python

  from pdfreader import PDFDocument

  with open("suspect.pdf", "rb") as stream:
      document = PDFDocument(stream)
      print("PDF version:", document.header.version)
      print("Pages indexed:", document.page_tree_statistics)

      page = document.page(1)
      print("First page:", page.MediaBox)

Then render one page at a time with
:class:`~pdfreader.viewer.SimplePDFViewer`. A failure while constructing the
document points to file structure, while a failure during page lookup or
rendering can be isolated to a page tree, resource, stream, font, or content
operator:

.. code-block:: python

  from pdfreader import SimplePDFViewer

  with open("suspect.pdf", "rb") as stream:
      viewer = SimplePDFViewer(stream)
      viewer.navigate(1)
      viewer.render()
      print(viewer.canvas.strings)

Best-effort recovery is not repair
-----------------------------------

The parser normally uses cross-reference tables or streams for object lookup.
For some real-world files, a referenced object is not listed in the index; the
parser can fall back to scanning indirect objects and can reload objects from
recorded offsets when bounded caches evict them. This may make a specific
nonconforming file readable, but it is best-effort recovery, not automatic PDF
repair or validation.

Do not infer that an object is correct because it was found. Check the values
your application needs, and retain a fallback for a different PDF parser or a
repairing tool when the input is untrusted or business-critical. pdfreader does
not rewrite, sanitize, rasterize, or OCR a damaged file.

Useful limits and boundaries
----------------------------

* The PDF header must be discoverable in the parser's supported header window;
  a missing header is a structural error.
* A missing or invalid ``startxref``, trailer, object, stream length, or page
  tree entry can fail at construction or later, when that value is requested.
* The parser targets the PDF 1.7 data model and recognizes a PDF 2.0 header,
  but PDF 2.0 feature support remains feature-specific. See
  :doc:`pdf-compatibility`.
* Keep a seekable binary stream open for the lifetime of a document or viewer;
  malformed-input diagnosis should use the original bytes, not a text-mode
  copy.

When opening a bug, provide a minimal shareable PDF, the operation that
failed, the full exception, and the expected result. The
:doc:`text-extraction` guide is the next step when the file parses but only
some glyphs are missing or incorrect.
